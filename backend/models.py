from datetime import datetime, timezone
from sqlalchemy import String, Text, Integer, Float, ForeignKey, DateTime, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, validates
from .database.db import Base
from .text_normalization import normalize_name

def now(): return datetime.now(timezone.utc)
class ProviderPreferences(Base):
    __tablename__ = 'provider_preferences'
    id: Mapped[int] = mapped_column(primary_key=True)
    director: Mapped[str | None] = mapped_column(String(32), nullable=True)
    voice: Mapped[str | None] = mapped_column(String(32), nullable=True)
    image: Mapped[str | None] = mapped_column(String(32), nullable=True)
    video: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lip_sync: Mapped[str | None] = mapped_column(String(32), nullable=True)
    local_config: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')

class PlanningRates(Base):
    __tablename__ = 'planning_rates'
    id: Mapped[int] = mapped_column(primary_key=True)
    rates_json: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')

class CreationReceipt(Base):
    __tablename__ = 'creation_receipts'
    token: Mapped[str] = mapped_column(String(36), primary_key=True)
    scope: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    resource_ids: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PaidVoicePreviewAttempt(Base):
    __tablename__ = 'paid_voice_preview_attempts'
    token: Mapped[str] = mapped_column(String(36), primary_key=True)
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'))
    estimate_token: Mapped[str] = mapped_column(String(64))
    estimate_micros: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='intent')
    remote_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    recovery_owner: Mapped[str | None] = mapped_column(String(36), nullable=True)
    recovery_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    confirmed_micros: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class VoiceCloneAttempt(Base):
    __tablename__ = 'voice_clone_attempts'
    token: Mapped[str] = mapped_column(String(36), primary_key=True)
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    estimate_micros: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='intent')
    voice_id: Mapped[str | None] = mapped_column(String(88), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class VideoTranscription(Base):
    __tablename__ = 'video_transcriptions'
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    source_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default='queued')
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    timings_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    purpose: Mapped[str] = mapped_column(String(20), default='transcript', server_default='transcript')
    cast_audio_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cast_groups_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    cast_assignments_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PaidDirectorAttempt(Base):
    __tablename__ = 'paid_director_attempts'
    token: Mapped[str] = mapped_column(String(36), primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'))
    estimate_token: Mapped[str] = mapped_column(String(64))
    estimate_micros: Mapped[int] = mapped_column(Integer)
    plan_revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='intent')
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class DirectorBatchCache(Base):
    __tablename__ = 'director_batch_cache'
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    annotations_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PaidSoundAttempt(Base):
    __tablename__ = 'paid_sound_attempts'
    token: Mapped[str] = mapped_column(String(36), primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'))
    estimate_token: Mapped[str] = mapped_column(String(64))
    estimate_micros: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='intent')
    sound_id: Mapped[int | None] = mapped_column(ForeignKey('sound_assets.id'), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class Novel(Base):
    __tablename__ = 'novels'
    id: Mapped[int] = mapped_column(primary_key=True)
    creation_marker: Mapped[str | None] = mapped_column(String(36), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    style: Mapped[str] = mapped_column(String(100), default='cinematic anime fantasy')
    music_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    music_metadata: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class Chapter(Base):
    __tablename__ = 'chapters'
    __table_args__ = (Index('uq_chapter_novel_number', 'novel_id', 'number', unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    creation_marker: Mapped[str | None] = mapped_column(String(36), nullable=True)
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
    voice_provider: Mapped[str | None] = mapped_column(String(30), nullable=True)
    speaking_rate: Mapped[float] = mapped_column(Float, default=1.0, server_default='1.0')
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
class Job(Base):
    __tablename__ = 'jobs'
    __table_args__ = (Index('uq_active_job_chapter', 'chapter_id', unique=True, sqlite_where=text("status IN ('queued', 'running')")), Index('ix_jobs_status_scheduled_at', 'status', 'scheduled_at'))
    id: Mapped[int] = mapped_column(primary_key=True)
    creation_marker: Mapped[str | None] = mapped_column(String(36), nullable=True)
    retry_marker: Mapped[str | None] = mapped_column(String(36), nullable=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approval_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_heartbeat: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lease_expires: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    status: Mapped[str] = mapped_column(String(30), default='queued')
    stage: Mapped[str] = mapped_column(String(100), default='queued')
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[int] = mapped_column(Integer, default=0)
    output: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_revision_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_estimate_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    voices_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    animation_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_overrides_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_rates_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    regenerate_images: Mapped[str] = mapped_column(Text, default='[]', server_default='[]')
    regenerate_speech: Mapped[str] = mapped_column(Text, default='[]', server_default='[]')
    sound_snapshot: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    sound_metadata_snapshot: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    music_metadata_snapshot: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    regenerated_sounds: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    image_assets_snapshot: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    image_hashes_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_hashes_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_snapshot: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    music_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    music_source: Mapped[str] = mapped_column(String(20), default='novel', server_default='novel')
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
    video_encoder: Mapped[str] = mapped_column(String(32), default='libx264', server_default='libx264')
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
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)

class RecurringSeries(Base):
    __tablename__ = 'recurring_series'
    id: Mapped[int] = mapped_column(primary_key=True)
    creation_marker: Mapped[str | None] = mapped_column(String(36), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default='1')
    __mapper_args__ = {'version_id_col': revision}
    template_job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id'), unique=True)
    interval_hours: Mapped[int] = mapped_column(Integer)
    max_occurrences: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default='active')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class RecurringOccurrence(Base):
    __tablename__ = 'recurring_occurrences'
    __table_args__ = (UniqueConstraint('series_id', 'number', name='uq_recurring_occurrence'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    series_id: Mapped[int] = mapped_column(ForeignKey('recurring_series.id'), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id'), unique=True)
    number: Mapped[int] = mapped_column(Integer)

class ProviderAttempt(Base):
    """Durable provider intent; dollar values are integer USD millionths."""
    __tablename__ = 'provider_attempts'
    __table_args__ = (UniqueConstraint('job_id', 'category', 'item_key', name='uq_provider_attempt_item'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id'), index=True)
    legacy_reservation_id: Mapped[int | None] = mapped_column(ForeignKey('usage_reservations.id'), nullable=True, unique=True)
    provider: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(20))
    item_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    estimate_micros: Mapped[int] = mapped_column(Integer)
    reserved_micros: Mapped[int] = mapped_column(Integer)
    confirmed_micros: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default='intent')
    remote_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    evidence_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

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
    __table_args__ = (Index('ix_story_facts_novel_chapter', 'novel_id', 'start_chapter'), Index('ix_story_facts_normalized_subject', 'novel_id', 'category', 'normalized_subject'), {'sqlite_autoincrement':True})
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'))
    category: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    normalized_subject: Mapped[str] = mapped_column(Text, default='', server_default='')
    normalized_content: Mapped[str] = mapped_column(Text, default='', server_default='')
    start_chapter: Mapped[int] = mapped_column(Integer)
    end_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    @validates('subject','content')
    def normalize_comparison_field(self, key, value):
        setattr(self, 'normalized_subject' if key=='subject' else 'normalized_content', normalize_name(value))
        return value

class StoryEntity(Base):
    __tablename__ = 'story_entities'
    __table_args__ = (UniqueConstraint('novel_id', 'character_id', name='uq_story_entity_character'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    category: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    known_from: Mapped[int] = mapped_column(Integer)
    character_id: Mapped[int | None] = mapped_column(ForeignKey('characters.id'), nullable=True)

class StoryFactEntity(Base):
    __tablename__ = 'story_fact_entities'
    __table_args__ = (UniqueConstraint('fact_id', 'entity_id', name='uq_story_fact_entity'), {'sqlite_autoincrement':True})
    id: Mapped[int] = mapped_column(primary_key=True)
    fact_id: Mapped[int] = mapped_column(ForeignKey('story_facts.id'), index=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey('story_entities.id'), index=True)

class SoundAsset(Base):
    __tablename__ = 'sound_assets'
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20), default='uploaded', server_default='uploaded')
    generation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    creator: Mapped[str] = mapped_column(String(200), default='', server_default='')
    source_description: Mapped[str] = mapped_column(String(500), default='', server_default='')
    license_description: Mapped[str] = mapped_column(String(500), default='', server_default='')
    attribution: Mapped[str] = mapped_column(String(1000), default='', server_default='')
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
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')

class CharacterAlias(Base):
    __tablename__ = 'character_aliases'
    __table_args__ = (UniqueConstraint('novel_id', 'normalized', name='uq_character_alias_novel_name'), {'sqlite_autoincrement':True})
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    normalized: Mapped[str] = mapped_column(String(200))
    known_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')

class ContinuityProposal(Base):
    __tablename__ = 'continuity_proposals'
    __table_args__ = (UniqueConstraint('chapter_id', 'fingerprint', name='uq_continuity_proposal_fingerprint'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    data_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default='pending', server_default='pending')
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    accepted_fact_id: Mapped[int | None] = mapped_column(ForeignKey('story_facts.id'), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class OverlapDecision(Base):
    __tablename__ = 'overlap_decisions'
    __table_args__ = (UniqueConstraint('first_id', 'second_id', name='uq_overlap_decision_pair'), {'sqlite_autoincrement':True})
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    first_id: Mapped[int] = mapped_column(ForeignKey('story_facts.id'))
    second_id: Mapped[int] = mapped_column(ForeignKey('story_facts.id'))
    signature: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class CharacterReferenceItem(Base):
    __tablename__ = 'character_reference_items'
    __table_args__ = (UniqueConstraint('character_id', 'image_asset_id', name='uq_character_reference_item'), {'sqlite_autoincrement':True})
    id: Mapped[int] = mapped_column(primary_key=True)
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), index=True)
    image_asset_id: Mapped[int] = mapped_column(ForeignKey('image_assets.id'))
    label: Mapped[str] = mapped_column(String(200), default='', server_default='')
    angle: Mapped[str] = mapped_column(String(100), default='', server_default='')
    expression: Mapped[str] = mapped_column(String(100), default='', server_default='')
    pose: Mapped[str] = mapped_column(String(100), default='', server_default='')
    approved: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    autopilot_authorized: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    start_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class ReferenceGenerationJob(Base):
    __tablename__ = 'reference_generation_jobs'
    __table_args__ = (Index('uq_active_reference_generation', 'character_id', unique=True, sqlite_where=text("status IN ('queued', 'running', 'finalizing')")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    creation_marker: Mapped[str | None] = mapped_column(String(36), nullable=True)
    retry_marker: Mapped[str | None] = mapped_column(String(36), nullable=True)
    character_id: Mapped[int] = mapped_column(ForeignKey('characters.id'), index=True)
    status: Mapped[str] = mapped_column(String(30), default='queued')
    prompt: Mapped[str] = mapped_column(Text)
    image_config: Mapped[str] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    reference_id: Mapped[int | None] = mapped_column(ForeignKey('character_reference_items.id'), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PaidReferenceAttempt(Base):
    __tablename__ = 'paid_reference_attempts'
    job_id: Mapped[int] = mapped_column(ForeignKey('reference_generation_jobs.id'), primary_key=True)
    estimate_micros: Mapped[int] = mapped_column(Integer)
    monthly_limit_micros: Mapped[int] = mapped_column(Integer)
    submission_started: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    remote_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PaidSceneCandidateAttempt(Base):
    """Durable intent for one explicitly approved standalone image request."""
    __tablename__ = 'paid_scene_candidate_attempts'
    token: Mapped[str] = mapped_column(String(36), primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'), index=True)
    scene_id: Mapped[str] = mapped_column(String(36))
    plan_revision: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(30))
    estimate_token: Mapped[str] = mapped_column(String(64))
    estimate_micros: Mapped[int] = mapped_column(Integer)
    monthly_limit_micros: Mapped[int] = mapped_column(Integer)
    request_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default='intent')
    remote_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey('image_assets.id'), nullable=True)
    recovery_owner: Mapped[str | None] = mapped_column(String(36), nullable=True)
    recovery_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PaidAnimationCandidateAttempt(Base):
    """A reserved, independently reviewable scene animation."""
    __tablename__ = 'paid_animation_candidate_attempts'
    token: Mapped[str] = mapped_column(String(36), primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'), index=True)
    scene_id: Mapped[str] = mapped_column(String(36))
    plan_revision: Mapped[int] = mapped_column(Integer)
    estimate_token: Mapped[str] = mapped_column(String(64))
    estimate_micros: Mapped[int] = mapped_column(Integer)
    monthly_limit_micros: Mapped[int] = mapped_column(Integer)
    request_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default='intent')
    remote_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    output_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confirmed_micros: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recovery_owner: Mapped[str | None] = mapped_column(String(36), nullable=True)
    recovery_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

class PlanRevision(Base):
    __tablename__ = 'plan_revisions'
    __table_args__ = (UniqueConstraint('chapter_id', 'version', name='uq_plan_revision_version'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey('chapters.id'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    plan_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class AutopilotRun(Base):
    """Durable orchestration state; provider credentials never belong here."""
    __tablename__ = 'autopilot_runs'
    id: Mapped[int] = mapped_column(primary_key=True)
    novel_id: Mapped[int] = mapped_column(ForeignKey('novels.id'), index=True)
    source_text: Mapped[str] = mapped_column(Text)
    source_hash: Mapped[str] = mapped_column(String(64))
    settings_json: Mapped[str] = mapped_column(Text)
    state_json: Mapped[str] = mapped_column(Text, default='{}', server_default='{}')
    stage: Mapped[str] = mapped_column(String(40), default='importing')
    status: Mapped[str] = mapped_column(String(30), default='queued', index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

class PaidCreativeProposal(Base):
    __tablename__ = 'paid_creative_proposals'
    token: Mapped[str] = mapped_column(ForeignKey('paid_director_attempts.token'), primary_key=True)
    scene_id: Mapped[str] = mapped_column(String(36))
    proposal_json: Mapped[str | None] = mapped_column(Text, nullable=True)
