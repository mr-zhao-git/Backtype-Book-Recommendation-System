"""TensorFlow/Keras 评分预测模型示例。

默认项目运行不依赖 tensorflow。本文件用于课程报告展示或后续扩展。
"""

try:
    import tensorflow as tf
except Exception:  # pragma: no cover
    tf = None


def build_rating_model(num_users: int, num_books: int, embed_dim: int = 16):
    if tf is None:
        raise ImportError("未安装 TensorFlow，请先执行：pip install tensorflow")

    user_input = tf.keras.layers.Input(shape=(1,), name="user_id")
    book_input = tf.keras.layers.Input(shape=(1,), name="book_id")
    user_vec = tf.keras.layers.Embedding(num_users + 1, embed_dim)(user_input)
    book_vec = tf.keras.layers.Embedding(num_books + 1, embed_dim)(book_input)
    x = tf.keras.layers.Concatenate()([tf.keras.layers.Flatten()(user_vec), tf.keras.layers.Flatten()(book_vec)])
    x = tf.keras.layers.Dense(64, activation="relu")(x)
    x = tf.keras.layers.Dropout(0.2)(x)
    x = tf.keras.layers.Dense(32, activation="relu")(x)
    output = tf.keras.layers.Dense(1, activation="linear")(x)
    model = tf.keras.Model(inputs=[user_input, book_input], outputs=output)
    model.compile(optimizer="adam", loss="mse", metrics=["mae"])
    return model
