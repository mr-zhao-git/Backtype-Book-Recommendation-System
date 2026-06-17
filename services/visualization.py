from collections import Counter

try:
    import plotly.graph_objects as go
    import plotly.express as px
except Exception:  # pragma: no cover
    go = None
    px = None


def _empty_chart(message="暂无数据"):
    return f'<div class="empty-chart">{message}</div>'


def _plot(fig):
    fig.update_layout(
        margin=dict(l=28, r=28, t=54, b=28),
        font=dict(family="Arial, Microsoft YaHei, sans-serif"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    return fig.to_html(full_html=False, include_plotlyjs="cdn", config={"displayModeBar": False})


def build_user_profile_charts(user, ratings, favorites, plans=None):
    plans = plans or []
    if not go or not px:
        return {"category": _empty_chart("未安装 Plotly，无法生成图表。"), "tag": _empty_chart("未安装 Plotly，无法生成图表。"), "score": _empty_chart("未安装 Plotly，无法生成图表。"), "plan": _empty_chart("未安装 Plotly，无法生成图表。")}

    category_counter = Counter()
    tag_counter = Counter()
    scores = []
    plan_counter = Counter()

    for rating in ratings:
        if rating.book.category:
            category_counter[rating.book.category.name] += rating.score
        for tag in rating.book.tags:
            tag_counter[tag.name] += 1
        scores.append(rating.score)

    for favorite in favorites:
        if favorite.book.category:
            category_counter[favorite.book.category.name] += 2
        for tag in favorite.book.tags:
            tag_counter[tag.name] += 2

    for plan in plans:
        plan_counter[plan.status] += 1
        if plan.book.category:
            category_counter[plan.book.category.name] += 1
        for tag in plan.book.tags:
            tag_counter[tag.name] += 1

    if category_counter:
        fig1 = go.Figure()
        fig1.add_trace(go.Scatterpolar(r=list(category_counter.values()), theta=list(category_counter.keys()), fill="toself", name="兴趣画像"))
        fig1.update_layout(title="BookDNA 阅读兴趣雷达图", height=380, polar=dict(radialaxis=dict(visible=True)))
        category_chart = _plot(fig1)
    else:
        category_chart = _empty_chart("你还没有评分、收藏或阅读计划，暂时无法生成画像。")

    if tag_counter:
        tags = tag_counter.most_common(10)
        fig2 = px.bar(x=[x[0] for x in tags], y=[x[1] for x in tags], title="偏好标签 Top10", labels={"x": "标签", "y": "兴趣强度"})
        fig2.update_layout(height=350)
        tag_chart = _plot(fig2)
    else:
        tag_chart = _empty_chart("暂无标签偏好数据。")

    if scores:
        fig3 = px.histogram(x=scores, nbins=5, title="我的评分分布", labels={"x": "评分", "y": "数量"})
        fig3.update_layout(height=330)
        score_chart = _plot(fig3)
    else:
        score_chart = _empty_chart("暂无评分数据。")

    if plan_counter:
        fig4 = px.pie(names=list(plan_counter.keys()), values=list(plan_counter.values()), title="阅读计划状态占比", hole=0.45)
        fig4.update_layout(height=330)
        plan_chart = _plot(fig4)
    else:
        plan_chart = _empty_chart("暂无阅读计划数据。")

    return {"category": category_chart, "tag": tag_chart, "score": score_chart, "plan": plan_chart}


def build_admin_charts(books, categories, tags, ratings):
    if not go or not px:
        return {"category": _empty_chart("未安装 Plotly，无法生成图表。"), "score": _empty_chart("未安装 Plotly，无法生成图表。"), "tag": _empty_chart("未安装 Plotly，无法生成图表。"), "hot": _empty_chart("未安装 Plotly，无法生成图表。")}

    category_counts = Counter([book.category.name if book.category else "未分类" for book in books])
    if category_counts:
        fig1 = px.pie(names=list(category_counts.keys()), values=list(category_counts.values()), title="平台图书分类占比", hole=0.38)
        category_chart = _plot(fig1)
    else:
        category_chart = _empty_chart("暂无图书分类数据。")

    score_values = [rating.score for rating in ratings]
    if score_values:
        fig2 = px.histogram(x=score_values, nbins=5, title="平台评分分布", labels={"x": "评分", "y": "数量"})
        score_chart = _plot(fig2)
    else:
        score_chart = _empty_chart("暂无评分数据。")

    top_tags = sorted(tags, key=lambda t: t.heat, reverse=True)[:10]
    if top_tags:
        fig3 = px.bar(x=[t.name for t in top_tags], y=[t.heat for t in top_tags], title="热门标签 Top10", labels={"x": "标签", "y": "热度"})
        tag_chart = _plot(fig3)
    else:
        tag_chart = _empty_chart("暂无标签数据。")

    hot_books = sorted(books, key=lambda b: b.hot_score, reverse=True)[:8]
    if hot_books:
        fig4 = px.bar(x=[b.title for b in hot_books], y=[b.hot_score for b in hot_books], title="综合热门作品 Top8", labels={"x": "作品", "y": "热度分"})
        hot_chart = _plot(fig4)
    else:
        hot_chart = _empty_chart("暂无热门图书数据。")

    return {"category": category_chart, "score": score_chart, "tag": tag_chart, "hot": hot_chart}
