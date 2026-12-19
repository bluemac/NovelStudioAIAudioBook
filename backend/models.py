from datetime import datetime, timezone
from sqlalchemy import String, Text, Integer, Float, ForeignKey, DateTime, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from .database.db import Base

def now(): return datetime.now(timezone.utc)
class Novel(Base):
    __tablename__ = 'novels'
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    style: Mapped[str] = mapped_column(String(100), default='cinematic anime fantasy')
    music_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class Chapter(Base):
    __tablename__ = 'chapters'
    __table_args__ = (Index('uq_chapter_novel_number', 'novel_id', 'number', unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'))
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default='imported')
    plan_revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
class Character(Base):
    __tablename__ = 'characters'
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default='')
    voice_id: Mapped[str] = mapped_column(String(100))
    speaking_rate: Mapped[float] = mapped_column(Float, default=1.0, server_default='1.0')
class Job(Base):
    __tablename__ = 'jobs'
    __table_args__ = (Index('uq_active_job_chapter', 'chapter_id', unique=True, sqlite_where=text("status IN ('queued', 'running')")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'))
    status: Mapped[str] = mapped_column(String(30), default='queued')
    stage: Mapped[str] = mapped_column(String(100), default='queued')
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[int] = mapped_column(Integer, default=0)
    output: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    voices_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_rates_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    regenerate_images: Mapped[str] = mapped_column(Text, default='[]', server_default='[]')
    regenerate_speech: Mapped[str] = mapped_column(Text, default='[]', server_default='[]')
    sound_snapshot: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    regenerated_sounds: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    image_assets_snapshot: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    music_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    music_volume: Mapped[float] = mapped_column(Float, default=0.15, server_default='0.15')
    ducking_ratio: Mapped[float] = mapped_column(Float, default=8.0, server_default='8')
    narrator_volume: Mapped[float] = mapped_column(Float, default=1.0, server_default='1.0')
    max_images: Mapped[int] = mapped_column(Integer, default=100, server_default='100')
    images_attempted: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    max_cost_micros: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    monthly_limit_micros: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    estimate_micros: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    reserved_micros: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    resolution: Mapped[str] = mapped_column(String(16), default='preview', server_default='preview')
    render_quality: Mapped[str] = mapped_column(String(16), default='fast', server_default='fast')
    embed_subtitles: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    normalize_audio: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    aspect_ratio: Mapped[str] = mapped_column(String(8), default='16:9', server_default='16:9')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

class UsageReservation(Base):
    __tablename__ = 'usage_reservations'
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id'))
    provider: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(40))
    amount_micros: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='reserved')
    usage_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)

class RemoteImageRequest(Base):
    """Durable intent for a potentially billable remote image submission."""
    __tablename__ = 'remote_image_requests'
    __table_args__ = (UniqueConstraint('job_id', 'cache_key', name='uq_remote_image_job_cache'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id'), index=True)
    cache_key: Mapped[str] = mapped_column(String(64))
    reservation_id: Mapped[int] = mapped_column(ForeignKey('usage_reservations.id'))
    remote_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class StoryFact(Base):
    __tablename__ = 'story_facts'
    __table_args__ = (Index('ix_story_facts_novel_chapter', 'novel_id', 'start_chapter'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'))
    category: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    start_chapter: Mapped[int] = mapped_column(Integer)
    end_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class SoundAsset(Base):
    __tablename__ = 'sound_assets'
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20), default='uploaded', server_default='uploaded')
    generation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class ImageAsset(Base):
    __tablename__ = 'image_assets'
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class CharacterReference(Base):
    __tablename__ = 'character_references'
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), primary_key=True)
    image_asset_id: Mapped[int] = mapped_column(ForeignKey('image_assets.id'))

class CharacterProfile(Base):
    __tablename__ = 'character_profiles'
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), primary_key=True)
    profile_json: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')

class CharacterAlias(Base):
    __tablename__ = 'character_aliases'
    __table_args__ = (UniqueConstraint('novel_id', 'normalized', name='uq_character_alias_novel_name'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    normalized: Mapped[str] = mapped_column(String(200))

class ContinuityProposal(Base):
    __tablename__ = 'continuity_proposals'
    __table_args__ = (UniqueConstraint('chapter_id', 'fingerprint', name='uq_continuity_proposal_fingerprint'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    data_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default='pending', server_default='pending')
    accepted_fact_id: Mapped[int | None] = mapped_column(ForeignKey('story_facts.id'), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class OverlapDecision(Base):
    __tablename__ = 'overlap_decisions'
    __table_args__ = (UniqueConstraint('first_id', 'second_id', name='uq_overlap_decision_pair'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    first_id: Mapped[int] = mapped_column(ForeignKey('story_facts.id'))
    second_id: Mapped[int] = mapped_column(ForeignKey('story_facts.id'))
    signature: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class CharacterReferenceItem(Base):
    __tablename__ = 'character_reference_items'
    __table_args__ = (UniqueConstraint('character_id', 'image_asset_id', name='uq_character_reference_item'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), index=True)
    image_asset_id: Mapped[int] = mapped_column(ForeignKey('image_assets.id'))
    label: Mapped[str] = mapped_column(String(200), default='', server_default='')
    angle: Mapped[str] = mapped_column(String(100), default='', server_default='')
    expression: Mapped[str] = mapped_column(String(100), default='', server_default='')
    pose: Mapped[str] = mapped_column(String(100), default='', server_default='')
    approved: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    start_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PlanRevision(Base):
    __tablename__ = 'plan_revisions'
    __table_args__ = (UniqueConstraint('chapter_id', 'version', name='uq_plan_revision_version'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    plan_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
