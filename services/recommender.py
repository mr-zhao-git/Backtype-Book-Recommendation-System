from collections import Counter, defaultdict
import math

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
except Exception:  # pragma: no cover
    TfidfVectorizer = None
    cosine_similarity = None


class HybridRecommender:
    """BookDNA 混合推荐引擎。

    推荐分由四部分组成：
    - 内容匹配：分类、标签、简介与用户兴趣画像的相似度；
    - 协同过滤：相似用户评分行为；
    - 预测偏好：预留 PyTorch/TensorFlow 模型入口；
    - 热门趋势：评分、收藏、浏览、阅读计划综合热度。
    """

    def __init__(self, db, Book, Rating, Favorite, Tag, SearchLog, ReadingPlan=None):
        self.db = db
        self.Book = Book
        self.Rating = Rating
        self.Favorite = Favorite
        self.Tag = Tag
        self.SearchLog = SearchLog
        self.ReadingPlan = ReadingPlan

    def book_text(self, book):
        category = book.category.name if book.category else ""
        tags = " ".join([tag.name for tag in book.tags])
        return f"{book.title} {book.author} {category} {tags} {book.description}"

    def user_profile_text(self, user_id):
        ratings = self.Rating.query.filter_by(user_id=user_id).all()
        favorites = self.Favorite.query.filter_by(user_id=user_id).all()
        search_logs = self.SearchLog.query.filter_by(user_id=user_id).order_by(self.SearchLog.created_at.desc()).limit(10).all()
        plans = self.ReadingPlan.query.filter_by(user_id=user_id).all() if self.ReadingPlan else []

        pieces = []
        for rating in ratings:
            if rating.score >= 4:
                pieces.extend([self.book_text(rating.book)] * 2)
                pieces.append(" ".join(rating.book.tag_names()))
        for favorite in favorites:
            pieces.extend([self.book_text(favorite.book)] * 2)
        for plan in plans:
            pieces.append(self.book_text(plan.book))
            pieces.append(plan.note)
        for log in search_logs:
            pieces.append(log.keyword)
        return " ".join(pieces)

    def user_profile_summary(self, user_id):
        ratings = self.Rating.query.filter_by(user_id=user_id).all()
        favorites = self.Favorite.query.filter_by(user_id=user_id).all()
        plans = self.ReadingPlan.query.filter_by(user_id=user_id).all() if self.ReadingPlan else []
        category_counter = Counter()
        tag_counter = Counter()

        for rating in ratings:
            if rating.book.category:
                category_counter[rating.book.category.name] += rating.score
            for tag in rating.book.tags:
                tag_counter[tag.name] += 1 + (1 if rating.score >= 4 else 0)
        for fav in favorites:
            if fav.book.category:
                category_counter[fav.book.category.name] += 2
            for tag in fav.book.tags:
                tag_counter[tag.name] += 2
        for plan in plans:
            if plan.book.category:
                category_counter[plan.book.category.name] += 1
            for tag in plan.book.tags:
                tag_counter[tag.name] += 1

        return {
            "top_categories": category_counter.most_common(5),
            "top_tags": tag_counter.most_common(8),
            "avg_score": round(sum(r.score for r in ratings) / len(ratings), 2) if ratings else 0,
            "rating_count": len(ratings),
            "favorite_count": len(favorites),
            "plan_count": len(plans),
        }

    def content_scores(self, user_id, candidate_books):
        profile_text = self.user_profile_text(user_id)
        if not profile_text.strip():
            return {book.id: 0 for book in candidate_books}

        texts = [profile_text] + [self.book_text(book) for book in candidate_books]
        if TfidfVectorizer and cosine_similarity:
            vectorizer = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b")
            matrix = vectorizer.fit_transform(texts)
            sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
            return {book.id: round(float(score) * 100, 4) for book, score in zip(candidate_books, sims)}

        profile_words = set(profile_text.split())
        result = {}
        for book in candidate_books:
            words = set(self.book_text(book).split())
            result[book.id] = 100 * len(profile_words & words) / max(len(profile_words | words), 1)
        return result

    def collaborative_scores(self, user_id, candidate_books):
        ratings = self.Rating.query.all()
        by_user = defaultdict(dict)
        for r in ratings:
            by_user[r.user_id][r.book_id] = r.score

        target = by_user.get(user_id, {})
        if not target:
            return {book.id: 0 for book in candidate_books}

        def cosine(a, b):
            common = set(a) & set(b)
            if not common:
                return 0
            dot = sum(a[i] * b[i] for i in common)
            norm_a = math.sqrt(sum(v * v for v in a.values()))
            norm_b = math.sqrt(sum(v * v for v in b.values()))
            return dot / (norm_a * norm_b) if norm_a and norm_b else 0

        similar_users = []
        for other_id, other_ratings in by_user.items():
            if other_id == user_id:
                continue
            sim = cosine(target, other_ratings)
            if sim > 0:
                similar_users.append((other_id, sim))

        scores = {book.id: 0 for book in candidate_books}
        for book in candidate_books:
            numerator, denominator = 0, 0
            for other_id, sim in similar_users:
                other_score = by_user[other_id].get(book.id)
                if other_score:
                    numerator += sim * other_score
                    denominator += sim
            scores[book.id] = round((numerator / denominator) * 20, 4) if denominator else 0
        return scores

    def trend_scores(self, candidate_books):
        if not candidate_books:
            return {}
        max_fav = max([book.favorite_count for book in candidate_books] + [1])
        max_view = max([book.view_count for book in candidate_books] + [1])
        max_rate = max([book.rating_count for book in candidate_books] + [1])
        max_plan = 1
        if self.ReadingPlan:
            plan_counts = {book.id: self.ReadingPlan.query.filter_by(book_id=book.id).count() for book in candidate_books}
            max_plan = max(list(plan_counts.values()) + [1])
        else:
            plan_counts = {book.id: 0 for book in candidate_books}

        result = {}
        for book in candidate_books:
            score_part = (book.avg_score / 5) * 100 if book.avg_score else 0
            fav_part = book.favorite_count / max_fav * 100
            view_part = book.view_count / max_view * 100
            rate_part = book.rating_count / max_rate * 100
            plan_part = plan_counts.get(book.id, 0) / max_plan * 100
            result[book.id] = round(score_part * 0.35 + fav_part * 0.18 + view_part * 0.17 + rate_part * 0.20 + plan_part * 0.10, 4)
        return result

    def build_reason(self, book, content_score, cf_score, trend_score):
        reasons = []
        if content_score >= 15:
            tags = "、".join(book.tag_names()[:3]) or (book.category.name if book.category else "相关")
            reasons.append(f"与你偏好的“{tags}”内容特征相似")
        if cf_score >= 40:
            reasons.append("与你评分习惯相近的用户也喜欢这本书")
        if trend_score >= 60:
            reasons.append("该书近期评分、收藏、浏览或阅读计划热度较高")
        if book.avg_score >= 4.5 and book.rating_count >= 2:
            reasons.append("平台用户综合评分较高")
        if not reasons:
            reasons.append("基于系统综合热度与图书质量进行补充推荐")
        return "；".join(reasons[:3])

    def personalized_recommendations(self, user_id, limit=10):
        rated_ids = {r.book_id for r in self.Rating.query.filter_by(user_id=user_id).all()}
        favorite_ids = {f.book_id for f in self.Favorite.query.filter_by(user_id=user_id).all()}
        plan_ids = {p.book_id for p in self.ReadingPlan.query.filter_by(user_id=user_id).all()} if self.ReadingPlan else set()
        excluded = rated_ids | favorite_ids

        candidates = self.Book.query.filter_by(status=1).all()
        candidates = [book for book in candidates if book.id not in excluded]
        if not candidates:
            candidates = self.Book.query.filter_by(status=1).all()

        content = self.content_scores(user_id, candidates)
        cf = self.collaborative_scores(user_id, candidates)
        trend = self.trend_scores(candidates)

        output = []
        for book in candidates:
            # 这里是深度学习预测评分的轻量替代入口，可替换为 ml/pytorch_ncf.py 或 ml/tensorflow_rating_model.py 输出。
            predicted = content.get(book.id, 0) * 0.55 + cf.get(book.id, 0) * 0.45
            plan_boost = 5 if book.id in plan_ids else 0
            final_score = (
                content.get(book.id, 0) * 0.35
                + cf.get(book.id, 0) * 0.30
                + predicted * 0.20
                + trend.get(book.id, 0) * 0.15
                + plan_boost
            )
            output.append({
                "book": book,
                "score": round(final_score, 2),
                "content_score": round(content.get(book.id, 0), 2),
                "cf_score": round(cf.get(book.id, 0), 2),
                "trend_score": round(trend.get(book.id, 0), 2),
                "predicted_score": round(predicted, 2),
                "reason": self.build_reason(book, content.get(book.id, 0), cf.get(book.id, 0), trend.get(book.id, 0)),
            })
        return sorted(output, key=lambda x: x["score"], reverse=True)[:limit]

    def similar_books(self, book_id, limit=4):
        target = self.Book.query.get(book_id)
        if not target:
            return []
        candidates = [book for book in self.Book.query.filter_by(status=1).all() if book.id != book_id]
        if not candidates:
            return []
        texts = [self.book_text(target)] + [self.book_text(book) for book in candidates]
        if TfidfVectorizer and cosine_similarity:
            vectorizer = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b")
            matrix = vectorizer.fit_transform(texts)
            sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
            paired = list(zip(candidates, sims))
        else:
            target_words = set(self.book_text(target).split())
            paired = []
            for book in candidates:
                words = set(self.book_text(book).split())
                sim = len(target_words & words) / max(len(target_words | words), 1)
                paired.append((book, sim))
        return [book for book, _ in sorted(paired, key=lambda x: x[1], reverse=True)[:limit]]
