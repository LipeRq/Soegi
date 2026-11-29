import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# テストは見本モード（AIを呼ばない）で動かす
os.environ["MOCK_MODE"] = "true"
os.environ.setdefault("SECRET_KEY", "test-secret-key")

# 見本の会社をテスト用の場所に写し、見本の社員を作る（リポジトリの data/ は書き換えない）
_companies = Path(tempfile.mkdtemp(prefix="bantou-tests-")) / "companies"
shutil.copytree(ROOT / "data" / "companies", _companies, ignore=shutil.ignore_patterns("app.db"))
sys.path.insert(0, str(ROOT / "scripts"))
from seed_demo_users import seed  # noqa: E402

seed(_companies)
os.environ["COMPANIES_DIR"] = str(_companies)
