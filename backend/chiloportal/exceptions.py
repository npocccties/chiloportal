class AppException(Exception):
    """取り込みなどで、処理を続けられないとき。detail に原因の詳しい内容（HTTP の状態など）を入れられる。"""

    def __init__(self, message, detail=""):
        super().__init__(message)
        self.detail = detail

    def describe(self):
        """画面や記録に出す説明（原因が分かれば括弧で添える）。"""
        return f"{self.args[0]}（{self.detail}）" if self.detail else self.args[0]
