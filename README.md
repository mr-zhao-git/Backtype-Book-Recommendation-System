# BookDNA 图书个性化推荐系统（用户端 + 管理端）

本项目基于 **Python + Flask** 开发，面向“图书个性化推荐系统”课程设计要求，系统划分为 **用户端** 和 **管理端**。

- 用户端重点实现：首页精品书籍推荐、书籍分类筛选、个人用户中心、观看历史、我的收藏、个性化推荐数据导出。
- 管理端保持后台原有内容展示：数据看板、图书管理、用户管理、评分管理、标签管理、实时图表反馈。

## 一、核心功能

### 1. 用户端

| 页面 | 地址 | 功能说明 |
|---|---|---|
| 首页 | `/user` | 针对精品书籍进行推荐，展示个性化推荐、快速分类入口、最近浏览、我的收藏 |
| 书籍分类 | `/user/categories` | 用户可以按照书籍种类筛选浏览图书，支持关键词搜索和排序 |
| 个人用户 | `/user/profile` | 展示观看历史、我的收藏、评分记录、阅读画像和个性化推荐数据 |
| 导出文档 | `/user/export` | 将当前用户的个性化推荐数据导出为 Word 可打开的 `.doc` 文档 |

用户端页面已进行卡片化、美观化布局，所有图书均支持自动生成封面，不需要额外准备图片。

### 2. 管理端

| 页面 | 地址 | 功能说明 |
|---|---|---|
| 管理端首页 | `/admin` | 原样展示管理端数据看板和实时图表 |
| 图书管理 | `/admin/books` | 新增、编辑、删除、上架、下架、生成封面 |
| 用户管理 | `/admin/users` | 查看用户、启用/禁用、重置密码 |
| 评分管理 | `/admin/ratings` | 查看和删除异常评分评论 |
| 标签管理 | `/admin/tags` | 新增和删除图书标签 |

管理端首页会实时反馈平台数据，包括用户数、图书数、评分数、收藏数、阅读计划数、热门图书、活跃用户和分类分布。

## 二、技术栈

| 类型 | 技术 |
|---|---|
| 后端语言 | Python |
| Web 框架 | Flask |
| 数据库 | SQLite + Flask-SQLAlchemy |
| 登录认证 | Flask-Login |
| 推荐算法 | 内容匹配、协同过滤思想、热门趋势融合 |
| 图书封面 | Flask 动态生成 SVG 图书封面 |
| 可视化 | Plotly + Canvas 实时图表 |
| 可选扩展 | scikit-learn、Matplotlib、Seaborn、PyTorch、TensorFlow |

说明：核心项目可以先不安装大型机器学习依赖，推荐算法内置轻量级备选实现，保证项目可以快速运行。

## 三、项目结构

```text
book_recommend_system_user_admin/
├── app.py
├── requirements.txt
├── requirements-visual-optional.txt
├── requirements-ml-optional.txt
├── README.md
├── services/
│   ├── recommender.py
│   ├── visualization.py
│   └── static_charts.py
├── ml/
│   ├── pytorch_ncf.py
│   └── tensorflow_rating_model.py
├── templates/
│   ├── user/
│   │   ├── home.html
│   │   ├── categories.html
│   │   └── profile.html
│   ├── admin/
│   │   ├── dashboard.html
│   │   ├── books.html
│   │   ├── users.html
│   │   ├── ratings.html
│   │   └── tags.html
│   ├── base.html
│   ├── index.html
│   ├── books.html
│   ├── book_detail.html
│   ├── recommendations.html
│   └── rankings.html
└── static/
    ├── css/style.css
    ├── js/main.js
    └── js/admin_live.js
```

## 四、运行环境建议

建议使用：

```bash
Python 3.10 或 Python 3.11
```

不建议使用 Python 3.13，因为部分数据科学库可能安装失败。

## 五、安装与启动

### 1. 进入项目目录

```bash
cd book_recommend_system_user_admin
```

### 2. 创建并激活虚拟环境

Linux / macOS：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

Windows：

```bash
python -m venv .venv
.venv\Scripts\activate
```

### 3. 安装核心依赖

建议使用 `python -m pip`，避免 pip 和 python 环境不一致：

```bash
python -m pip install --upgrade pip setuptools wheel -i https://pypi.tuna.tsinghua.edu.cn/simple
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 4. 启动项目

```bash
python app.py
```

浏览器访问：

```text
http://127.0.0.1:5000
```

首次运行会自动创建 SQLite 数据库和演示数据。


## 本版界面调整说明

- 取消未登录首页中的“用户端 / 管理端入口模块”和顶部平台统计模块。
- 未登录访问 `/` 时直接进入登录页。
- 普通用户登录成功后直接进入 `/user` 用户系统首页。
- 管理员登录成功后直接进入 `/admin` 管理端实时数据看板。
- 用户系统保留三个主页面：首页、书籍分类、个人用户。
- 管理端页面内容保持原样展示，包括数据总览、图书管理、用户管理、评分管理、标签管理。

## 六、默认账号

| 角色 | 用户名 | 密码 |
|---|---|---|
| 管理员 | admin | admin123 |
| 普通用户 | reader | user123 |
| 普通用户 | alice | user123 |
| 普通用户 | bob | user123 |
| 普通用户 | cindy | user123 |

## 七、推荐演示流程

1. 使用 `reader / user123` 登录。
2. 进入 `/user` 用户首页，查看精品书籍推荐。
3. 进入 `/user/categories`，按书籍分类筛选浏览图书。
4. 点击图书详情，进行评分、收藏或加入阅读计划。
5. 进入 `/user/profile`，查看观看历史、我的收藏和个性化推荐数据。
6. 点击“导出个性化推荐文档”，下载当前用户的推荐数据文档。
7. 使用 `admin / admin123` 登录，进入 `/admin` 查看管理端原样数据看板。

## 八、可选依赖

如需安装数据科学与机器学习扩展，可根据需要安装：

```bash
python -m pip install -r requirements-visual-optional.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
python -m pip install -r requirements-ml-optional.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

其中：

- `requirements-visual-optional.txt` 用于 Matplotlib / Seaborn 静态图表导出；
- `requirements-ml-optional.txt` 用于 PyTorch / TensorFlow 深度学习模型扩展。
