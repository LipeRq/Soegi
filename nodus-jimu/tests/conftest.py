import os

# テストは見本モード（読み取りサービスを呼ばない）で動かす
os.environ["MOCK_MODE"] = "true"
os.environ.setdefault("SECRET_KEY", "test-secret-key")
