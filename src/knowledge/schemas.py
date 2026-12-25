from __future__ import annotations

from pydantic import BaseModel, Field


class SentenceRhythm(BaseModel):
    summary: str = Field(description="Mô tả nhịp câu đặc trưng của kênh")
    avg_sentence_length: str = Field(description="Ví dụ: ngắn 6-12 từ, xen kẽ câu dài chiêm nghiệm")
    pacing_notes: list[str] = Field(default_factory=list)


class VocabularyProfile(BaseModel):
    pronouns: list[str] = Field(default_factory=list, description="Cách xưng hô đặc trưng")
    preferred_words: list[str] = Field(default_factory=list)
    colloquialisms: list[str] = Field(default_factory=list)
    avoid_style: list[str] = Field(default_factory=list)


class ExampleSnippet(BaseModel):
    topic: str
    excerpt: str
    why_it_fits: str


class HookItem(BaseModel):
    id: str
    pattern: str = Field(description="Cấu trúc/mẫu hook mở đầu 1-3 giây")
    example: str = Field(description="Ví dụ cụ thể đúng giọng kênh")
    best_for: str = Field(default="", description="Khi nào nên dùng hook này")


class VideoFormat(BaseModel):
    id: str = Field(description="snake_case không dấu, ví dụ: mot_do_vat_mot_ky_uc")
    name: str
    description: str
    structure: list[str] = Field(default_factory=list, description="Các bước cấu trúc video theo thứ tự")
    best_emotion_types: list[str] = Field(default_factory=list)


class ExtractedChannelProfile(BaseModel):
    tone: list[str] = Field(default_factory=list, description="5-8 tính từ mô tả giọng điệu")
    sentence_rhythm: SentenceRhythm
    vocabulary: VocabularyProfile
    openings: list[str] = Field(default_factory=list, description="Các cách mở bài đặc trưng")
    endings: list[str] = Field(default_factory=list, description="Các cách kết bài đặc trưng")
    banned_phrases: list[str] = Field(default_factory=list, description="Cụm từ lệch giọng kênh")
    examples: list[ExampleSnippet] = Field(default_factory=list, description="5-8 đoạn mẫu tiêu biểu trích từ corpus")
    hook_library: list[HookItem] = Field(default_factory=list, description="10-15 mẫu hook đúng giọng")
    formats: list[VideoFormat] = Field(default_factory=list, description="8-12 format video đa dạng")


class ChannelStyleProfile(ExtractedChannelProfile):
    channel_id: str
    version: int = 1
    model_used: str = ""
    source_doc_count: int = 0
    note: str = ""
    updated_at: str = ""
