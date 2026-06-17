"""PyTorch 神经协同过滤模型示例。

默认项目运行不依赖 torch。本文件用于课程报告展示或后续扩展：
用户 ID 与图书 ID 经过 Embedding 后拼接，再通过 MLP 预测评分。
"""

try:
    import torch
    import torch.nn as nn
except Exception:  # pragma: no cover
    torch = None
    nn = None


if nn:
    class NeuralCollaborativeFiltering(nn.Module):
        def __init__(self, num_users: int, num_books: int, embed_dim: int = 16):
            super().__init__()
            self.user_embedding = nn.Embedding(num_users + 1, embed_dim)
            self.book_embedding = nn.Embedding(num_books + 1, embed_dim)
            self.mlp = nn.Sequential(
                nn.Linear(embed_dim * 2, 64),
                nn.ReLU(),
                nn.Dropout(0.2),
                nn.Linear(64, 32),
                nn.ReLU(),
                nn.Linear(32, 1),
            )

        def forward(self, user_ids, book_ids):
            user_vec = self.user_embedding(user_ids)
            book_vec = self.book_embedding(book_ids)
            x = torch.cat([user_vec, book_vec], dim=1)
            return self.mlp(x).squeeze(1)
else:
    class NeuralCollaborativeFiltering:  # pragma: no cover
        def __init__(self, *args, **kwargs):
            raise ImportError("未安装 PyTorch，请先执行：pip install torch")
