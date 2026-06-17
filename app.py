import os
from datetime import datetime, timedelta
from functools import wraps
from html import escape
from collections import Counter, defaultdict

from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, Response
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

from services.recommender import HybridRecommender
from services.visualization import build_admin_charts, build_user_profile_charts
from services.static_charts import export_static_charts

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "book-dna-pro-secret-key")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///book_recommend.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# SQLite 默认会存放在 instance/book_recommend.db，首次启动自动初始化演示数据。
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "请先登录后再访问该页面。"

book_tags = db.Table(
    "book_tags",
    db.Column("book_id", db.Integer, db.ForeignKey("books.id"), primary_key=True),
    db.Column("tag_id", db.Integer, db.ForeignKey("tags.id"), primary_key=True),
)


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(120), default="")
    role = db.Column(db.String(20), default="user")
    status = db.Column(db.Integer, default=1)
    bio = db.Column(db.String(255), default="这个人很神秘，还没有填写阅读宣言。")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    ratings = db.relationship("Rating", back_populates="user", cascade="all, delete-orphan")
    favorites = db.relationship("Favorite", back_populates="user", cascade="all, delete-orphan")
    plans = db.relationship("ReadingPlan", back_populates="user", cascade="all, delete-orphan")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_active(self) -> bool:
        return self.status == 1


class Category(db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    description = db.Column(db.String(255), default="")
    icon = db.Column(db.String(30), default="📚")
    books = db.relationship("Book", back_populates="category")


class Tag(db.Model):
    __tablename__ = "tags"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    heat = db.Column(db.Integer, default=0)


class Book(db.Model):
    __tablename__ = "books"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    author = db.Column(db.String(100), nullable=False)
    publisher = db.Column(db.String(120), default="")
    publish_year = db.Column(db.Integer, default=2024)
    isbn = db.Column(db.String(40), default="")
    description = db.Column(db.Text, default="")
    cover_url = db.Column(db.String(255), default="")
    avg_score = db.Column(db.Float, default=0)
    rating_count = db.Column(db.Integer, default=0)
    favorite_count = db.Column(db.Integer, default=0)
    view_count = db.Column(db.Integer, default=0)
    status = db.Column(db.Integer, default=1)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"))
    category = db.relationship("Category", back_populates="books")
    tags = db.relationship("Tag", secondary=book_tags, backref=db.backref("books", lazy="dynamic"))
    ratings = db.relationship("Rating", back_populates="book", cascade="all, delete-orphan")
    favorites = db.relationship("Favorite", back_populates="book", cascade="all, delete-orphan")
    plans = db.relationship("ReadingPlan", back_populates="book", cascade="all, delete-orphan")

    def tag_names(self):
        return [tag.name for tag in self.tags]

    @property
    def hot_score(self):
        # 将评分、评分人数、收藏量、浏览量融合，避免“单人满分”霸榜。
        return round(
            (self.avg_score * 20) * 0.40
            + min(self.rating_count * 6, 100) * 0.20
            + min(self.favorite_count * 8, 100) * 0.20
            + min(self.view_count / 2, 100) * 0.20,
            2,
        )


class Rating(db.Model):
    __tablename__ = "ratings"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    score = db.Column(db.Float, nullable=False)
    comment = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship("User", back_populates="ratings")
    book = db.relationship("Book", back_populates="ratings")
    __table_args__ = (db.UniqueConstraint("user_id", "book_id", name="uq_user_book_rating"),)


class Favorite(db.Model):
    __tablename__ = "favorites"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship("User", back_populates="favorites")
    book = db.relationship("Book", back_populates="favorites")
    __table_args__ = (db.UniqueConstraint("user_id", "book_id", name="uq_user_book_favorite"),)


class ReadingPlan(db.Model):
    __tablename__ = "reading_plans"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    status = db.Column(db.String(20), default="想读")  # 想读 / 在读 / 已读
    progress = db.Column(db.Integer, default=0)
    note = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship("User", back_populates="plans")
    book = db.relationship("Book", back_populates="plans")
    __table_args__ = (db.UniqueConstraint("user_id", "book_id", name="uq_user_book_plan"),)




class BrowseHistory(db.Model):
    __tablename__ = "browse_histories"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    view_count = db.Column(db.Integer, default=1)
    last_viewed_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship("User", backref=db.backref("histories", cascade="all, delete-orphan", lazy="dynamic"))
    book = db.relationship("Book", backref=db.backref("browse_histories", cascade="all, delete-orphan", lazy="dynamic"))
    __table_args__ = (db.UniqueConstraint("user_id", "book_id", name="uq_user_book_history"),)


class SearchLog(db.Model):
    __tablename__ = "search_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    keyword = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class RecommendLog(db.Model):
    __tablename__ = "recommend_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    recommend_score = db.Column(db.Float, default=0)
    reason = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def admin_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash("该页面仅管理员可访问。", "warning")
            return redirect(url_for("index"))
        return func(*args, **kwargs)

    return wrapper


def update_book_stats(book_id: int) -> None:
    book = Book.query.get(book_id)
    if not book:
        return
    ratings = Rating.query.filter_by(book_id=book_id).all()
    book.rating_count = len(ratings)
    book.avg_score = round(sum(r.score for r in ratings) / len(ratings), 2) if ratings else 0
    book.favorite_count = Favorite.query.filter_by(book_id=book_id).count()
    db.session.commit()


def get_recommender():
    return HybridRecommender(db, Book, Rating, Favorite, Tag, SearchLog, ReadingPlan)


COVER_PALETTES = [
    ("#4f46e5", "#7c3aed", "#eef2ff"),
    ("#0f766e", "#14b8a6", "#ecfeff"),
    ("#be123c", "#f97316", "#fff7ed"),
    ("#1d4ed8", "#06b6d4", "#eff6ff"),
    ("#6d28d9", "#db2777", "#fdf2f8"),
    ("#166534", "#84cc16", "#f7fee7"),
]


def _cover_palette(book):
    seed = sum(ord(ch) for ch in (book.title or "BookDNA")) % len(COVER_PALETTES)
    return COVER_PALETTES[seed]


def book_cover_url(book):
    if not book:
        return url_for("static", filename="images/book.svg")
    if book.cover_url:
        return book.cover_url
    return url_for("book_cover_svg", book_id=book.id)


def build_cover_svg(book):
    primary, secondary, light = _cover_palette(book)
    author = escape(book.author or "未知作者")
    category = escape(book.category.name if book.category else "图书")
    tags = " · ".join([escape(t.name) for t in book.tags[:3]]) or "BookDNA"
    raw = book.title or "未命名图书"
    title_lines = [escape(raw[i:i+6]) for i in range(0, len(raw), 6)] or ["BookDNA"]
    title_tspans = "".join([f'<tspan x="40" dy="{0 if i == 0 else 42}">{line}</tspan>' for i, line in enumerate(title_lines[:4])])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="420" height="560" viewBox="0 0 420 560">
      <defs>
        <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="{primary}"/>
          <stop offset="1" stop-color="{secondary}"/>
        </linearGradient>
        <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
          <feDropShadow dx="0" dy="18" stdDeviation="18" flood-color="#111827" flood-opacity=".24"/>
        </filter>
      </defs>
      <rect width="420" height="560" rx="32" fill="url(#g)"/>
      <circle cx="345" cy="72" r="92" fill="#ffffff" opacity=".16"/>
      <circle cx="70" cy="490" r="130" fill="#ffffff" opacity=".10"/>
      <rect x="28" y="28" width="364" height="504" rx="28" fill="rgba(255,255,255,.12)" stroke="rgba(255,255,255,.40)"/>
      <rect x="40" y="48" width="116" height="36" rx="18" fill="{light}" opacity=".95"/>
      <text x="98" y="72" text-anchor="middle" font-size="18" font-weight="800" fill="{primary}" font-family="Arial, Microsoft YaHei">{category}</text>
      <text x="40" y="166" font-size="42" font-weight="900" fill="#ffffff" font-family="Arial, Microsoft YaHei">{title_tspans}</text>
      <line x1="40" y1="360" x2="260" y2="360" stroke="#ffffff" stroke-width="3" opacity=".55"/>
      <text x="40" y="405" font-size="24" font-weight="700" fill="#ffffff" opacity=".92" font-family="Arial, Microsoft YaHei">{author}</text>
      <text x="40" y="448" font-size="17" fill="#ffffff" opacity=".76" font-family="Arial, Microsoft YaHei">{tags}</text>
      <g filter="url(#shadow)">
        <rect x="278" y="390" width="82" height="108" rx="14" fill="#fff" opacity=".92"/>
        <rect x="292" y="410" width="54" height="7" rx="3" fill="{primary}" opacity=".75"/>
        <rect x="292" y="430" width="44" height="7" rx="3" fill="{secondary}" opacity=".55"/>
        <rect x="292" y="450" width="54" height="7" rx="3" fill="{primary}" opacity=".35"/>
      </g>
      <text x="40" y="508" font-size="18" font-weight="800" fill="#ffffff" opacity=".9" font-family="Arial, Microsoft YaHei">BookDNA 智能生成封面</text>
    </svg>"""



@app.context_processor
def inject_globals():
    return {
        "all_categories": Category.query.order_by(Category.name.asc()).all(),
        "all_tags": Tag.query.order_by(Tag.heat.desc(), Tag.name.asc()).limit(28).all(),
        "now": datetime.now(),
        "book_cover": book_cover_url,
    }


@app.template_filter("datefmt")
def datefmt(value, fmt="%Y-%m-%d"):
    return value.strftime(fmt) if value else "-"


@app.route("/")
def index():
    # 入口页不再展示“用户端/管理端入口卡片”和平台统计模块。
    # 未登录用户直接进入登录页；普通用户进入用户系统首页；管理员进入管理端实时数据看板。
    if not current_user.is_authenticated:
        return redirect(url_for("login"))
    if current_user.is_admin:
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("user_dashboard"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()
        if not username or not password:
            flash("用户名和密码不能为空。", "danger")
            return redirect(url_for("register"))
        if User.query.filter_by(username=username).first():
            flash("用户名已存在。", "warning")
            return redirect(url_for("register"))
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash("注册成功，请登录。", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    # 已登录用户访问登录页时，按角色直接跳转，避免再次出现入口选择模块。
    if current_user.is_authenticated and request.method == "GET":
        return redirect(url_for("admin_dashboard" if current_user.is_admin else "user_dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        user = User.query.filter_by(username=username).first()
        if not user or not user.check_password(password):
            flash("用户名或密码错误。", "danger")
            return redirect(url_for("login"))
        if user.status != 1:
            flash("当前账号已被禁用，请联系管理员。", "warning")
            return redirect(url_for("login"))
        login_user(user)
        flash("登录成功。", "success")
        if user.is_admin:
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("user_dashboard"))
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("你已退出登录。", "info")
    return redirect(url_for("login"))


@app.route("/books")
def books():
    keyword = request.args.get("q", "").strip()
    category_id = request.args.get("category", "").strip()
    tag_name = request.args.get("tag", "").strip()
    min_score = request.args.get("min_score", "").strip()
    order = request.args.get("order", "hot")

    query = Book.query.filter_by(status=1)
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(db.or_(Book.title.like(like), Book.author.like(like), Book.description.like(like), Book.publisher.like(like)))
        db.session.add(SearchLog(user_id=current_user.id if current_user.is_authenticated else None, keyword=keyword))
        db.session.commit()
    if category_id:
        query = query.filter(Book.category_id == int(category_id))
    if tag_name:
        query = query.join(Book.tags).filter(Tag.name == tag_name)
    if min_score:
        query = query.filter(Book.avg_score >= float(min_score))

    if order == "score":
        query = query.order_by(Book.avg_score.desc(), Book.rating_count.desc())
    elif order == "favorite":
        query = query.order_by(Book.favorite_count.desc(), Book.avg_score.desc())
    elif order == "view":
        query = query.order_by(Book.view_count.desc(), Book.avg_score.desc())
    elif order == "new":
        query = query.order_by(Book.created_at.desc())
    else:
        query = query.order_by(Book.favorite_count.desc(), Book.avg_score.desc(), Book.view_count.desc())

    book_list = query.all()
    return render_template(
        "books.html",
        books=book_list,
        keyword=keyword,
        category_id=category_id,
        tag_name=tag_name,
        min_score=min_score,
        order=order,
    )


@app.route("/books/<int:book_id>")
def book_detail(book_id):
    book = Book.query.get_or_404(book_id)
    if book.status != 1 and (not current_user.is_authenticated or not current_user.is_admin):
        flash("该图书暂未上架。", "warning")
        return redirect(url_for("books"))
    book.view_count += 1
    if current_user.is_authenticated:
        history = BrowseHistory.query.filter_by(user_id=current_user.id, book_id=book_id).first()
        if history:
            history.view_count += 1
            history.last_viewed_at = datetime.utcnow()
        else:
            db.session.add(BrowseHistory(user_id=current_user.id, book_id=book_id))
    db.session.commit()

    user_rating = None
    is_favorite = False
    plan = None
    if current_user.is_authenticated:
        user_rating = Rating.query.filter_by(user_id=current_user.id, book_id=book_id).first()
        is_favorite = Favorite.query.filter_by(user_id=current_user.id, book_id=book_id).first() is not None
        plan = ReadingPlan.query.filter_by(user_id=current_user.id, book_id=book_id).first()
    similar_books = get_recommender().similar_books(book_id, limit=4)
    comments = Rating.query.filter(Rating.book_id == book_id, Rating.comment != "").order_by(Rating.updated_at.desc()).limit(8).all()
    return render_template(
        "book_detail.html",
        book=book,
        user_rating=user_rating,
        is_favorite=is_favorite,
        similar_books=similar_books,
        comments=comments,
        plan=plan,
    )


@app.route("/books/<int:book_id>/rate", methods=["POST"])
@login_required
def rate_book(book_id):
    score = float(request.form.get("score", 0))
    comment = request.form.get("comment", "").strip()
    if score < 1 or score > 5:
        flash("评分必须在 1 到 5 分之间。", "danger")
        return redirect(url_for("book_detail", book_id=book_id))
    rating = Rating.query.filter_by(user_id=current_user.id, book_id=book_id).first()
    if not rating:
        rating = Rating(user_id=current_user.id, book_id=book_id)
        db.session.add(rating)
    rating.score = score
    rating.comment = comment
    rating.updated_at = datetime.utcnow()
    db.session.commit()
    update_book_stats(book_id)
    flash("评分保存成功，推荐系统会根据你的反馈持续优化。", "success")
    return redirect(url_for("book_detail", book_id=book_id))


@app.route("/books/<int:book_id>/rating/delete", methods=["POST"])
@login_required
def delete_rating(book_id):
    rating = Rating.query.filter_by(user_id=current_user.id, book_id=book_id).first()
    if rating:
        db.session.delete(rating)
        db.session.commit()
        update_book_stats(book_id)
        flash("评分已删除。", "info")
    return redirect(url_for("book_detail", book_id=book_id))


@app.route("/books/<int:book_id>/favorite", methods=["POST"])
@login_required
def toggle_favorite(book_id):
    favorite = Favorite.query.filter_by(user_id=current_user.id, book_id=book_id).first()
    if favorite:
        db.session.delete(favorite)
        flash("已取消收藏。", "info")
    else:
        db.session.add(Favorite(user_id=current_user.id, book_id=book_id))
        flash("收藏成功。", "success")
    db.session.commit()
    update_book_stats(book_id)
    return redirect(url_for("book_detail", book_id=book_id))


@app.route("/books/<int:book_id>/plan", methods=["POST"])
@login_required
def save_reading_plan(book_id):
    status = request.form.get("status", "想读")
    progress = int(request.form.get("progress", 0) or 0)
    note = request.form.get("note", "").strip()
    progress = max(0, min(100, progress))
    plan = ReadingPlan.query.filter_by(user_id=current_user.id, book_id=book_id).first()
    if not plan:
        plan = ReadingPlan(user_id=current_user.id, book_id=book_id)
        db.session.add(plan)
    plan.status = status
    plan.progress = progress
    plan.note = note
    plan.updated_at = datetime.utcnow()
    db.session.commit()
    flash("阅读计划已保存。", "success")
    return redirect(url_for("book_detail", book_id=book_id))


@app.route("/plans/<int:plan_id>/delete", methods=["POST"])
@login_required
def delete_plan(plan_id):
    plan = ReadingPlan.query.get_or_404(plan_id)
    if plan.user_id != current_user.id and not current_user.is_admin:
        flash("无权操作该阅读计划。", "danger")
        return redirect(url_for("profile"))
    db.session.delete(plan)
    db.session.commit()
    flash("阅读计划已删除。", "info")
    return redirect(url_for("profile"))


@app.route("/recommendations")
@login_required
def recommendations():
    recommender = get_recommender()
    items = recommender.personalized_recommendations(current_user.id, limit=12)
    RecommendLog.query.filter_by(user_id=current_user.id).delete()
    for item in items:
        db.session.add(
            RecommendLog(
                user_id=current_user.id,
                book_id=item["book"].id,
                recommend_score=item["score"],
                reason=item["reason"],
            )
        )
    db.session.commit()
    return render_template("recommendations.html", recommendations=items)


@app.route("/rankings")
def rankings():
    books_all = Book.query.filter_by(status=1).all()
    high_score = sorted(books_all, key=lambda b: (b.avg_score, b.rating_count), reverse=True)[:10]
    favorite_rank = sorted(books_all, key=lambda b: b.favorite_count, reverse=True)[:10]
    view_rank = sorted(books_all, key=lambda b: b.view_count, reverse=True)[:10]
    hot_rank = sorted(books_all, key=lambda b: b.hot_score, reverse=True)[:10]
    return render_template(
        "rankings.html",
        high_score=high_score,
        favorite_rank=favorite_rank,
        view_rank=view_rank,
        hot_rank=hot_rank,
    )


@app.route("/reviews")
def reviews():
    q = request.args.get("q", "").strip()
    query = Rating.query.filter(Rating.comment != "")
    if q:
        like = f"%{q}%"
        query = query.join(Book).filter(db.or_(Book.title.like(like), Rating.comment.like(like)))
    items = query.order_by(Rating.updated_at.desc()).limit(60).all()
    return render_template("reviews.html", reviews=items, q=q)


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        current_user.bio = request.form.get("bio", "").strip() or current_user.bio
        db.session.commit()
        flash("个人阅读宣言已更新。", "success")
        return redirect(url_for("profile"))

    ratings = Rating.query.filter_by(user_id=current_user.id).order_by(Rating.updated_at.desc()).all()
    favorites = Favorite.query.filter_by(user_id=current_user.id).order_by(Favorite.created_at.desc()).all()
    plans = ReadingPlan.query.filter_by(user_id=current_user.id).order_by(ReadingPlan.updated_at.desc()).all()
    charts = build_user_profile_charts(current_user, ratings, favorites, plans)
    profile_summary = get_recommender().user_profile_summary(current_user.id)
    return render_template(
        "profile.html",
        ratings=ratings,
        favorites=favorites,
        plans=plans,
        charts=charts,
        profile_summary=profile_summary,
    )


@app.route("/api/recommendations")
@login_required
def api_recommendations():
    data = get_recommender().personalized_recommendations(current_user.id, limit=8)
    return jsonify([
        {"id": item["book"].id, "title": item["book"].title, "score": item["score"], "reason": item["reason"]}
        for item in data
    ])


@app.route("/api/books/search")
def api_book_search():
    q = request.args.get("q", "").strip()
    query = Book.query.filter_by(status=1)
    if q:
        like = f"%{q}%"
        query = query.filter(db.or_(Book.title.like(like), Book.author.like(like)))
    books_list = query.order_by(Book.avg_score.desc()).limit(8).all()
    return jsonify([
        {"id": b.id, "title": b.title, "author": b.author, "score": b.avg_score, "url": url_for("book_detail", book_id=b.id)}
        for b in books_list
    ])


@app.route("/user")
@login_required
def user_dashboard():
    books_all = Book.query.filter_by(status=1).all()
    featured_book = sorted(books_all, key=lambda b: (b.avg_score, b.favorite_count, b.view_count), reverse=True)[0] if books_all else None
    recommendations_preview = get_recommender().personalized_recommendations(current_user.id, limit=6)
    hot_books = sorted(books_all, key=lambda b: b.hot_score, reverse=True)[:6]
    categories = Category.query.order_by(Category.name.asc()).all()
    histories = BrowseHistory.query.filter_by(user_id=current_user.id).order_by(BrowseHistory.last_viewed_at.desc()).limit(6).all()
    favorites = Favorite.query.filter_by(user_id=current_user.id).order_by(Favorite.created_at.desc()).limit(6).all()
    return render_template(
        "user/home.html",
        featured_book=featured_book,
        recommendations=recommendations_preview,
        hot_books=hot_books,
        categories=categories,
        histories=histories,
        favorites=favorites,
    )


@app.route("/user/categories")
@login_required
def user_categories():
    category_id = request.args.get("category", "").strip()
    order = request.args.get("order", "hot")
    keyword = request.args.get("q", "").strip()
    query = Book.query.filter_by(status=1)
    active_category = None
    if category_id:
        active_category = Category.query.get(int(category_id))
        query = query.filter(Book.category_id == int(category_id))
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(db.or_(Book.title.like(like), Book.author.like(like), Book.description.like(like)))
        db.session.add(SearchLog(user_id=current_user.id, keyword=keyword))
        db.session.commit()
    if order == "score":
        query = query.order_by(Book.avg_score.desc(), Book.rating_count.desc())
    elif order == "favorite":
        query = query.order_by(Book.favorite_count.desc(), Book.avg_score.desc())
    elif order == "view":
        query = query.order_by(Book.view_count.desc(), Book.avg_score.desc())
    elif order == "new":
        query = query.order_by(Book.created_at.desc())
    else:
        query = query.order_by(Book.favorite_count.desc(), Book.avg_score.desc(), Book.view_count.desc())
    books_list = query.all()
    categories = Category.query.order_by(Category.name.asc()).all()
    return render_template(
        "user/categories.html",
        books=books_list,
        categories=categories,
        active_category=active_category,
        category_id=category_id,
        order=order,
        keyword=keyword,
    )


@app.route("/user/profile", methods=["GET", "POST"])
@login_required
def user_profile():
    if request.method == "POST":
        current_user.bio = request.form.get("bio", "").strip() or current_user.bio
        db.session.commit()
        flash("个人阅读宣言已更新。", "success")
        return redirect(url_for("user_profile"))

    histories = BrowseHistory.query.filter_by(user_id=current_user.id).order_by(BrowseHistory.last_viewed_at.desc()).all()
    favorites = Favorite.query.filter_by(user_id=current_user.id).order_by(Favorite.created_at.desc()).all()
    ratings = Rating.query.filter_by(user_id=current_user.id).order_by(Rating.updated_at.desc()).all()
    plans = ReadingPlan.query.filter_by(user_id=current_user.id).order_by(ReadingPlan.updated_at.desc()).all()
    recommendations_preview = get_recommender().personalized_recommendations(current_user.id, limit=8)
    charts = build_user_profile_charts(current_user, ratings, favorites, plans)
    profile_summary = get_recommender().user_profile_summary(current_user.id)
    return render_template(
        "user/profile.html",
        histories=histories,
        favorites=favorites,
        ratings=ratings,
        plans=plans,
        recommendations=recommendations_preview,
        charts=charts,
        profile_summary=profile_summary,
    )


@app.route("/user/export")
@login_required
def user_export_recommendations():
    recommendations = get_recommender().personalized_recommendations(current_user.id, limit=12)
    histories = BrowseHistory.query.filter_by(user_id=current_user.id).order_by(BrowseHistory.last_viewed_at.desc()).limit(20).all()
    favorites = Favorite.query.filter_by(user_id=current_user.id).order_by(Favorite.created_at.desc()).limit(20).all()
    ratings = Rating.query.filter_by(user_id=current_user.id).order_by(Rating.updated_at.desc()).limit(20).all()
    profile_summary = get_recommender().user_profile_summary(current_user.id)

    def rows(items):
        html_rows = ""
        for i, item in enumerate(items, start=1):
            book = item["book"]
            html_rows += f"<tr><td>{i}</td><td>{escape(book.title)}</td><td>{escape(book.author)}</td><td>{item['score']}</td><td>{escape(item['reason'])}</td></tr>"
        return html_rows or "<tr><td colspan='5'>暂无推荐数据</td></tr>"

    top_categories = "、".join([f"{escape(k)}({round(v, 1)})" for k, v in profile_summary.get("top_categories", [])]) or "暂无"
    top_tags = "、".join([f"{escape(k)}" for k, v in profile_summary.get("top_tags", [])]) or "暂无"
    history_text = "、".join([escape(h.book.title) for h in histories[:10]]) or "暂无"
    favorite_text = "、".join([escape(f.book.title) for f in favorites[:10]]) or "暂无"
    rating_text = "、".join([f"{escape(r.book.title)}({r.score}分)" for r in ratings[:10]]) or "暂无"

    html = f"""<!doctype html>
<html><head><meta charset=\"utf-8\"><title>BookDNA 个性化推荐报告</title>
<style>body{{font-family:Microsoft YaHei,Arial;line-height:1.8;color:#172033}}h1{{color:#4f46e5}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #d7deef;padding:8px 10px}}th{{background:#eef2ff}}</style>
</head><body>
<h1>BookDNA 个性化推荐报告</h1>
<p><b>用户：</b>{escape(current_user.username)}　<b>导出时间：</b>{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
<h2>一、个人阅读画像</h2>
<p><b>偏好分类：</b>{top_categories}</p>
<p><b>偏好标签：</b>{top_tags}</p>
<p><b>平均评分：</b>{profile_summary.get('avg_score', 0)}　<b>评分数：</b>{profile_summary.get('rating_count', 0)}　<b>收藏数：</b>{profile_summary.get('favorite_count', 0)}</p>
<h2>二、浏览历史与收藏</h2>
<p><b>最近浏览：</b>{history_text}</p>
<p><b>我的收藏：</b>{favorite_text}</p>
<p><b>我的评分：</b>{rating_text}</p>
<h2>三、个性化推荐列表</h2>
<table><thead><tr><th>序号</th><th>图书名称</th><th>作者</th><th>推荐得分</th><th>推荐理由</th></tr></thead><tbody>{rows(recommendations)}</tbody></table>
<p>本报告由 BookDNA 图书个性化推荐系统自动生成，可用于课程设计演示和个人阅读数据归档。</p>
</body></html>"""
    filename = f"BookDNA_{current_user.username}_recommendations.doc"
    return Response("\ufeff" + html, mimetype="application/msword", headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.route("/covers/book/<int:book_id>.svg")
def book_cover_svg(book_id):
    book = Book.query.get_or_404(book_id)
    return Response(build_cover_svg(book), mimetype="image/svg+xml")


@app.route("/admin")
@login_required
@admin_required
def admin_dashboard():
    charts = build_admin_charts(Book.query.all(), Category.query.all(), Tag.query.all(), Rating.query.all())
    stats = {
        "users": User.query.count(),
        "books": Book.query.count(),
        "ratings": Rating.query.count(),
        "favorites": Favorite.query.count(),
        "plans": ReadingPlan.query.count(),
    }
    recent_ratings = Rating.query.order_by(Rating.updated_at.desc()).limit(8).all()
    recent_logs = RecommendLog.query.order_by(RecommendLog.created_at.desc()).limit(8).all()
    return render_template(
        "admin/dashboard.html",
        charts=charts,
        stats=stats,
        recent_ratings=recent_ratings,
        recent_logs=recent_logs,
    )




@app.route("/admin/api/realtime")
@login_required
@admin_required
def admin_api_realtime():
    today = datetime.utcnow().date()
    days = [(today - timedelta(days=i)) for i in range(6, -1, -1)]
    labels = [d.strftime("%m-%d") for d in days]
    rating_by_day = defaultdict(int)
    favorite_by_day = defaultdict(int)
    plan_by_day = defaultdict(int)
    for r in Rating.query.all():
        rating_by_day[r.created_at.date()] += 1
    for f in Favorite.query.all():
        favorite_by_day[f.created_at.date()] += 1
    for p in ReadingPlan.query.all():
        plan_by_day[p.created_at.date()] += 1
    books = Book.query.all()
    top_books = sorted(books, key=lambda b: b.hot_score, reverse=True)[:8]
    top_users = sorted(User.query.filter_by(role="user").all(), key=lambda u: len(u.ratings) + len(u.favorites) + len(u.plans), reverse=True)[:6]
    categories = Counter([b.category.name if b.category else "未分类" for b in books])
    return jsonify({
        "stats": {
            "users": User.query.count(),
            "books": Book.query.count(),
            "ratings": Rating.query.count(),
            "favorites": Favorite.query.count(),
            "plans": ReadingPlan.query.count(),
            "reviews": Rating.query.filter(Rating.comment != "").count(),
            "views": sum(b.view_count for b in books),
        },
        "trend": {
            "labels": labels,
            "ratings": [rating_by_day[d] for d in days],
            "favorites": [favorite_by_day[d] for d in days],
            "plans": [plan_by_day[d] for d in days],
        },
        "top_books": [{"title": b.title, "hot": b.hot_score, "views": b.view_count, "favorites": b.favorite_count} for b in top_books],
        "top_users": [{"username": u.username, "active": len(u.ratings) + len(u.favorites) + len(u.plans)} for u in top_users],
        "categories": [{"name": name, "value": value} for name, value in categories.items()],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/admin/charts/export", methods=["POST"])
@login_required
@admin_required
def admin_export_charts():
    try:
        output_dir = os.path.join(app.static_folder, "generated")
        files = export_static_charts(Book.query.all(), Rating.query.all(), output_dir)
        if files:
            flash("静态图表已导出到 static/generated 目录。", "success")
        else:
            flash("暂无足够数据导出图表。", "warning")
    except RuntimeError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/books")
@login_required
@admin_required
def admin_books():
    keyword = request.args.get("q", "").strip()
    query = Book.query
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(db.or_(Book.title.like(like), Book.author.like(like), Book.publisher.like(like)))
    books_list = query.order_by(Book.created_at.desc()).all()
    return render_template("admin/books.html", books=books_list, keyword=keyword)


def sync_book_tags(book, tag_string: str):
    book.tags = []
    names = [t.strip() for t in tag_string.replace("，", ",").split(",") if t.strip()]
    for name in names:
        tag = Tag.query.filter_by(name=name).first()
        if not tag:
            tag = Tag(name=name)
            db.session.add(tag)
        tag.heat += 1
        book.tags.append(tag)


def fill_book_from_form(book):
    book.title = request.form.get("title", "").strip()
    book.author = request.form.get("author", "").strip()
    book.publisher = request.form.get("publisher", "").strip()
    book.publish_year = int(request.form.get("publish_year", 2024) or 2024)
    book.isbn = request.form.get("isbn", "").strip()
    book.category_id = int(request.form.get("category_id"))
    book.description = request.form.get("description", "").strip()
    book.cover_url = request.form.get("cover_url", "").strip()
    book.status = int(request.form.get("status", 1))


@app.route("/admin/books/new", methods=["GET", "POST"])
@login_required
@admin_required
def admin_book_new():
    if request.method == "POST":
        book = Book()
        fill_book_from_form(book)
        db.session.add(book)
        db.session.commit()
        if not book.cover_url:
            book.cover_url = f"/covers/book/{book.id}.svg"
        sync_book_tags(book, request.form.get("tags", ""))
        db.session.commit()
        flash("图书新增成功。", "success")
        return redirect(url_for("admin_books"))
    return render_template("admin/book_form.html", book=None)


@app.route("/admin/books/<int:book_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def admin_book_edit(book_id):
    book = Book.query.get_or_404(book_id)
    if request.method == "POST":
        fill_book_from_form(book)
        if not book.cover_url:
            book.cover_url = f"/covers/book/{book.id}.svg"
        sync_book_tags(book, request.form.get("tags", ""))
        db.session.commit()
        flash("图书修改成功。", "success")
        return redirect(url_for("admin_books"))
    return render_template("admin/book_form.html", book=book)


@app.route("/admin/books/<int:book_id>/toggle", methods=["POST"])
@login_required
@admin_required
def admin_book_toggle(book_id):
    book = Book.query.get_or_404(book_id)
    book.status = 0 if book.status == 1 else 1
    db.session.commit()
    flash("图书上架状态已更新。", "success")
    return redirect(url_for("admin_books"))


@app.route("/admin/books/<int:book_id>/generate-cover", methods=["POST"])
@login_required
@admin_required
def admin_book_generate_cover(book_id):
    book = Book.query.get_or_404(book_id)
    book.cover_url = f"/covers/book/{book.id}.svg"
    db.session.commit()
    flash(f"《{book.title}》封面已根据书名、分类和标签自动生成。", "success")
    return redirect(url_for("admin_books"))


@app.route("/admin/books/<int:book_id>/delete", methods=["POST"])
@login_required
@admin_required
def admin_book_delete(book_id):
    book = Book.query.get_or_404(book_id)
    db.session.delete(book)
    db.session.commit()
    flash("图书已删除。", "info")
    return redirect(url_for("admin_books"))


@app.route("/admin/users")
@login_required
@admin_required
def admin_users():
    keyword = request.args.get("q", "").strip()
    query = User.query
    if keyword:
        query = query.filter(User.username.like(f"%{keyword}%"))
    users = query.order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", users=users, keyword=keyword)


@app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
@login_required
@admin_required
def admin_user_toggle(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash("不能禁用当前登录的管理员账号。", "warning")
    else:
        user.status = 0 if user.status == 1 else 1
        db.session.commit()
        flash("用户状态已更新。", "success")
    return redirect(url_for("admin_users"))


@app.route("/admin/users/<int:user_id>/reset", methods=["POST"])
@login_required
@admin_required
def admin_user_reset_password(user_id):
    user = User.query.get_or_404(user_id)
    user.set_password("123456")
    db.session.commit()
    flash(f"用户 {user.username} 的密码已重置为 123456。", "success")
    return redirect(url_for("admin_users"))


@app.route("/admin/ratings")
@login_required
@admin_required
def admin_ratings():
    keyword = request.args.get("q", "").strip()
    query = Rating.query.join(Book).join(User)
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(db.or_(Book.title.like(like), User.username.like(like), Rating.comment.like(like)))
    ratings = query.order_by(Rating.updated_at.desc()).all()
    return render_template("admin/ratings.html", ratings=ratings, keyword=keyword)


@app.route("/admin/ratings/<int:rating_id>/delete", methods=["POST"])
@login_required
@admin_required
def admin_rating_delete(rating_id):
    rating = Rating.query.get_or_404(rating_id)
    book_id = rating.book_id
    db.session.delete(rating)
    db.session.commit()
    update_book_stats(book_id)
    flash("异常评分已删除。", "info")
    return redirect(url_for("admin_ratings"))


@app.route("/admin/tags", methods=["GET", "POST"])
@login_required
@admin_required
def admin_tags():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name and not Tag.query.filter_by(name=name).first():
            db.session.add(Tag(name=name, heat=0))
            db.session.commit()
            flash("标签已新增。", "success")
        else:
            flash("标签为空或已存在。", "warning")
        return redirect(url_for("admin_tags"))
    tags = Tag.query.order_by(Tag.heat.desc(), Tag.name.asc()).all()
    return render_template("admin/tags.html", tags=tags)


@app.route("/admin/tags/<int:tag_id>/delete", methods=["POST"])
@login_required
@admin_required
def admin_tag_delete(tag_id):
    tag = Tag.query.get_or_404(tag_id)
    db.session.delete(tag)
    db.session.commit()
    flash("标签已删除。", "info")
    return redirect(url_for("admin_tags"))


@app.cli.command("init-db")
def init_db_command():
    """初始化数据库：flask --app app.py init-db"""
    init_database(force=True)
    print("数据库初始化完成。管理员：admin / admin123，普通用户：reader / user123")


def init_database(force=False):
    with app.app_context():
        if force:
            db.drop_all()
        db.create_all()
        if User.query.first():
            return
        seed_database()


def seed_database():
    categories = [
        ("文学", "小说、散文、诗歌等文学作品", "📖"),
        ("科幻", "科幻、未来世界、技术幻想", "🚀"),
        ("历史", "历史文化、人物传记、社会演变", "🏛️"),
        ("计算机", "编程、人工智能、软件工程", "💻"),
        ("心理学", "认知、情绪、人格与行为", "🧠"),
        ("管理", "商业、管理、成长方法论", "📈"),
        ("艺术", "美学、设计、摄影、音乐", "🎨"),
    ]
    category_map = {}
    for name, desc, icon in categories:
        c = Category(name=name, description=desc, icon=icon)
        db.session.add(c)
        category_map[name] = c
    db.session.flush()

    users = []
    for username, email, role, password, bio in [
        ("admin", "admin@example.com", "admin", "admin123", "管理员账号，用于图书、用户、标签和数据维护。"),
        ("reader", "reader@example.com", "user", "user123", "偏爱科幻、人工智能和技术类图书。"),
        ("alice", "alice@example.com", "user", "user123", "喜欢文学、成长和治愈类作品。"),
        ("bob", "bob@example.com", "user", "user123", "偏爱悬疑、历史和社会观察类图书。"),
        ("cindy", "cindy@example.com", "user", "user123", "正在学习 Python 与数据科学。"),
    ]:
        user = User(username=username, email=email, role=role, bio=bio)
        user.set_password(password)
        db.session.add(user)
        users.append(user)
    db.session.flush()
    admin, reader, alice, bob, cindy = users

    samples = [
        ("三体", "刘慈欣", "重庆出版社", 2008, "9787536692930", "科幻", "硬科幻,宇宙,想象力,经典", "讲述人类文明与三体文明之间的交流、碰撞与博弈，是中国科幻文学的重要代表作品。"),
        ("流浪地球", "刘慈欣", "中国华侨出版社", 2016, "9787511360804", "科幻", "科幻,未来,家园,灾难", "面对太阳危机，人类启动地球发动机带着地球逃离太阳系，展现宏大的未来想象。"),
        ("球状闪电", "刘慈欣", "四川科学技术出版社", 2005, "9787536455382", "科幻", "科幻,物理,成长,悬念", "以球状闪电研究为线索，呈现科学探索、战争伦理与个人命运的交织。"),
        ("活着", "余华", "作家出版社", 1993, "9787506365437", "文学", "现实主义,人生,苦难,经典", "以普通人的一生展现时代变迁与生命韧性，语言朴素却极具力量。"),
        ("许三观卖血记", "余华", "作家出版社", 1995, "9787506365680", "文学", "现实主义,家庭,命运,温情", "讲述许三观用卖血支撑家庭生活的故事，体现普通人的坚韧与温情。"),
        ("白夜行", "东野圭吾", "南海出版公司", 2008, "9787544258609", "文学", "悬疑,推理,人性,犯罪", "围绕一桩未解案件展开，展现复杂的人性与命运纠缠。"),
        ("解忧杂货店", "东野圭吾", "南海出版公司", 2014, "9787544270878", "文学", "治愈,成长,温暖,人生", "通过一家杂货店连接不同时空的人生烦恼，故事温暖而富有启发。"),
        ("人类简史", "尤瓦尔·赫拉利", "中信出版社", 2014, "9787508647357", "历史", "历史,社会,文明,认知", "从认知革命、农业革命到科学革命，重新理解人类社会发展。"),
        ("万历十五年", "黄仁宇", "生活·读书·新知三联书店", 1997, "9787108009821", "历史", "历史,明朝,制度,经典", "通过万历十五年这一切片观察明代政治制度与社会结构。"),
        ("明朝那些事儿", "当年明月", "中国海关出版社", 2009, "9787801656087", "历史", "历史,明朝,通俗,人物", "用通俗幽默的方式讲述明朝历史，兼具可读性与知识性。"),
        ("Python编程：从入门到实践", "Eric Matthes", "人民邮电出版社", 2020, "9787115546081", "计算机", "Python,编程,入门,实践", "适合编程初学者学习 Python 基础、项目开发和数据处理。"),
        ("流畅的Python", "Luciano Ramalho", "人民邮电出版社", 2017, "9787115454157", "计算机", "Python,进阶,编程,工程", "深入讲解 Python 语言特性、数据模型与高级编程技巧。"),
        ("深度学习", "Ian Goodfellow", "人民邮电出版社", 2017, "9787115461476", "计算机", "人工智能,深度学习,机器学习,神经网络", "系统介绍深度学习基础理论、神经网络模型与应用方法。"),
        ("机器学习", "周志华", "清华大学出版社", 2016, "9787302423287", "计算机", "机器学习,算法,数据科学,人工智能", "机器学习领域经典教材，覆盖监督学习、无监督学习和模型评估。"),
        ("乌合之众", "古斯塔夫·勒庞", "中央编译出版社", 2014, "9787511721780", "心理学", "心理学,群体,社会,经典", "分析群体心理特征以及个人在群体中的行为变化。"),
        ("自卑与超越", "阿尔弗雷德·阿德勒", "民主与建设出版社", 2018, "9787513918560", "心理学", "心理学,成长,人格,自我", "从个体心理学角度探讨自卑、成长与人生意义。"),
        ("高效能人士的七个习惯", "史蒂芬·柯维", "中国青年出版社", 2018, "9787500649038", "管理", "管理,成长,效率,方法论", "通过七个习惯帮助个人提升目标管理、沟通协作与自我成长能力。"),
        ("原则", "瑞·达利欧", "中信出版社", 2018, "9787508684031", "管理", "管理,决策,商业,成长", "总结作者在工作和生活中的原则体系，强调理性决策与持续进化。"),
        ("月亮与六便士", "毛姆", "浙江文艺出版社", 2017, "9787533936020", "文学", "文学,理想,人生,经典", "以艺术追求为主线，探讨理想、现实与个体选择。"),
        ("追风筝的人", "卡勒德·胡赛尼", "上海人民出版社", 2006, "9787208061644", "文学", "成长,救赎,友情,人性", "围绕友情、背叛与救赎展开，情感真挚动人。"),
        ("图解HTTP", "上野宣", "人民邮电出版社", 2014, "9787115351531", "计算机", "Web,网络,HTTP,入门", "以图解形式讲解 HTTP 协议、Web 通信与网络基础知识。"),
        ("设计中的设计", "原研哉", "山东人民出版社", 2010, "9787209041065", "艺术", "设计,美学,生活,创意", "以设计思维重新审视日常生活，适合视觉设计与产品设计入门。"),
        ("写给大家看的设计书", "Robin Williams", "人民邮电出版社", 2016, "9787115404404", "艺术", "设计,排版,视觉,入门", "用亲切方式讲解对比、重复、对齐、亲密性等设计原则。"),
    ]

    tag_cache = {}
    books_created = []
    for idx, (title, author, publisher, year, isbn, category, tags, desc) in enumerate(samples, start=1):
        book = Book(
            title=title,
            author=author,
            publisher=publisher,
            publish_year=year,
            isbn=isbn,
            category=category_map[category],
            description=desc,
            view_count=20 + idx * 17,
        )
        db.session.add(book)
        for tag_name in [t.strip() for t in tags.split(",")]:
            tag = tag_cache.get(tag_name) or Tag.query.filter_by(name=tag_name).first()
            if not tag:
                tag = Tag(name=tag_name, heat=0)
                db.session.add(tag)
                db.session.flush()
            tag.heat += 1
            tag_cache[tag_name] = tag
            book.tags.append(tag)
        books_created.append(book)
    db.session.flush()
    for book in books_created:
        book.cover_url = f"/covers/book/{book.id}.svg"
    db.session.flush()

    title_map = {book.title: book for book in books_created}
    demo_scores = [
        (reader, "三体", 5, "想象力非常震撼，适合喜欢硬科幻的读者。"),
        (reader, "流浪地球", 4.5, "宏大的末日设定，很有画面感。"),
        (reader, "机器学习", 4.5, "算法体系完整，适合做项目报告参考。"),
        (reader, "深度学习", 4, "理论较多，但深度学习框架学习很有帮助。"),
        (reader, "图解HTTP", 4, "Web 基础讲得清楚。"),
        (alice, "活着", 5, "朴素但很有力量，看完很难忘。"),
        (alice, "许三观卖血记", 4.5, "普通人的温情与坚韧写得很好。"),
        (alice, "追风筝的人", 4.5, "救赎主题很打动人。"),
        (alice, "解忧杂货店", 4, "适合想读温暖治愈故事的时候。"),
        (bob, "白夜行", 5, "悬疑氛围强，人性描写很深。"),
        (bob, "解忧杂货店", 4.5, "结构巧妙，阅读体验轻松。"),
        (bob, "人类简史", 4, "视野很开阔。"),
        (bob, "明朝那些事儿", 4.5, "通俗易读，适合历史入门。"),
        (alice, "三体", 4, "虽然不是常读类型，但设定很精彩。"),
        (bob, "三体", 4.5, "科幻设定非常完整。"),
        (cindy, "Python编程：从入门到实践", 5, "练手项目很多，适合初学。"),
        (cindy, "流畅的Python", 4, "进阶内容丰富。"),
        (cindy, "写给大家看的设计书", 4.5, "前端页面排版也可以借鉴。"),
        (admin, "原则", 4.5, "适合管理和决策类阅读。"),
        (admin, "高效能人士的七个习惯", 4.5, "个人成长经典。"),
    ]
    for user, title, score, comment in demo_scores:
        db.session.add(Rating(user=user, book=title_map[title], score=score, comment=comment))
    db.session.flush()

    favorite_titles = {
        reader: ["三体", "机器学习", "Python编程：从入门到实践", "图解HTTP"],
        alice: ["活着", "追风筝的人", "解忧杂货店", "设计中的设计"],
        bob: ["白夜行", "人类简史", "明朝那些事儿"],
        cindy: ["Python编程：从入门到实践", "写给大家看的设计书", "流畅的Python"],
    }
    for user, titles in favorite_titles.items():
        for title in titles:
            db.session.add(Favorite(user=user, book=title_map[title]))

    plans = [
        (reader, "球状闪电", "想读", 0, "三体之后准备继续读刘慈欣作品。"),
        (reader, "流畅的Python", "在读", 35, "每天读一个章节。"),
        (alice, "月亮与六便士", "想读", 0, "想了解理想与现实的冲突。"),
        (bob, "万历十五年", "在读", 60, "制度分析部分很有意思。"),
        (cindy, "深度学习", "想读", 0, "后续机器学习模型需要补充理论。"),
    ]
    for user, title, status, progress, note in plans:
        db.session.add(ReadingPlan(user=user, book=title_map[title], status=status, progress=progress, note=note))

    demo_histories = {
        reader: ["三体", "机器学习", "深度学习", "图解HTTP", "流畅的Python"],
        alice: ["活着", "解忧杂货店", "追风筝的人", "月亮与六便士"],
        bob: ["白夜行", "人类简史", "万历十五年", "明朝那些事儿"],
        cindy: ["Python编程：从入门到实践", "流畅的Python", "写给大家看的设计书", "深度学习"],
    }
    for user, titles in demo_histories.items():
        for offset, title in enumerate(titles):
            db.session.add(BrowseHistory(user=user, book=title_map[title], view_count=1 + offset, last_viewed_at=datetime.utcnow() - timedelta(days=offset)))
    db.session.commit()

    for book in books_created:
        update_book_stats(book.id)
    db.session.commit()


@app.before_request
def ensure_database():
    db_path = os.path.join(app.instance_path, "book_recommend.db")
    if not os.path.exists(app.instance_path):
        os.makedirs(app.instance_path)
    db.create_all()
    if not User.query.first():
        seed_database()


if __name__ == "__main__":
    init_database(force=False)
    app.run(debug=True, host="127.0.0.1", port=5000)
