import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

ROOT = Path(os.environ.get('NOVELSTUDIO_STORAGE', Path(__file__).resolve().parents[2] / 'storage')).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.environ.get('DATABASE_URL', f'sqlite:///{ROOT / "novelstudio.db"}')
engine = create_engine(DATABASE_URL, connect_args={'check_same_thread': False} if DATABASE_URL.startswith('sqlite') else {})
Session = sessionmaker(bind=engine, expire_on_commit=False)
class Base(DeclarativeBase):
    pass
