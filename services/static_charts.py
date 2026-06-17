"""Matplotlib + Seaborn 静态图表导出工具。

Plotly 负责页面交互式图表；本模块用于课程报告截图或后台导出 PNG 图表。
"""
from collections import Counter
from pathlib import Path


def export_static_charts(books, ratings, output_dir):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import seaborn as sns
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("未安装 Matplotlib 或 Seaborn，无法导出静态图表。") from exc

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    files = []

    category_counts = Counter([b.category.name if b.category else "未分类" for b in books])
    if category_counts:
        plt.figure(figsize=(9, 5))
        sns.barplot(x=list(category_counts.keys()), y=list(category_counts.values()))
        plt.title("平台图书分类数量统计")
        plt.xlabel("分类")
        plt.ylabel("数量")
        plt.tight_layout()
        path = output / "category_count.png"
        plt.savefig(path, dpi=160)
        plt.close()
        files.append(str(path))

    scores = [r.score for r in ratings]
    if scores:
        plt.figure(figsize=(9, 5))
        sns.histplot(scores, bins=5, kde=True)
        plt.title("平台评分分布")
        plt.xlabel("评分")
        plt.ylabel("数量")
        plt.tight_layout()
        path = output / "score_distribution.png"
        plt.savefig(path, dpi=160)
        plt.close()
        files.append(str(path))

    return files
