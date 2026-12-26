"""视频相关数据模型。"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class VideoStudio(BaseModel):
    name: str = ""
    query: str = ""
    url: str = ""
    icon_url: str = ""


class VideoItem(BaseModel):
    """列表/卡片中的视频摘要。"""

    video_id: str
    title: str
    cover_url: str = ""
    duration: str = ""
    view_count: int = 0
    like_rate: str = ""
    studio: Optional[VideoStudio] = None


class VideoStream(BaseModel):
    quality: str
    url: str          # 上游原始地址
    play_url: str     # 经由本服务转发的播放地址（支持 Range）


class VideoType(BaseModel):
    name: str = ""
    query: str = ""


class VideoTag(BaseModel):
    name: str = ""
    query: str = ""


class VideoDetail(VideoItem):
    subtitle: str = ""
    description: str = ""
    upload_date: str = ""
    video_type: Optional[VideoType] = None
    tags: list[VideoTag] = Field(default_factory=list)
    streams: list[VideoStream] = Field(default_factory=list)
    default_quality: str = ""
    series_title: str = ""
    series_videos: list[VideoItem] = Field(default_factory=list)
    related_videos: list[VideoItem] = Field(default_factory=list)


class Banner(BaseModel):
    video_id: str = ""
    title: str = ""
    description: str = ""
    cover_url: str = ""


class HomeSection(BaseModel):
    key: str
    title: str
    query: str = ""
    videos: list[VideoItem] = Field(default_factory=list)


class HomeData(BaseModel):
    banners: list[Banner] = Field(default_factory=list)
    sections: list[HomeSection] = Field(default_factory=list)
    daily_rank: list[VideoItem] = Field(default_factory=list)
    monthly_rank: list[VideoItem] = Field(default_factory=list)


class SearchResult(BaseModel):
    page: int = 1
    total_pages: int = 0
    has_next: bool = False
    videos: list[VideoItem] = Field(default_factory=list)


class OptionItem(BaseModel):
    value: str
    label: str


class TagGroup(BaseModel):
    category: str
    items: list[OptionItem] = Field(default_factory=list)


class SearchOptions(BaseModel):
    genres: list[OptionItem] = Field(default_factory=list)
    sorts: list[OptionItem] = Field(default_factory=list)
    durations: list[OptionItem] = Field(default_factory=list)
    tags: list[TagGroup] = Field(default_factory=list)


class VideoComment(BaseModel):
    comment_id: str = ""
    user_avatar: str = ""
    username: str = ""
    comment_time: str = ""
    comment_content: str = ""
    like_count: int = 0
    reply_count: int = 0


class CommentReply(BaseModel):
    user_avatar: str = ""
    username: str = ""
    reply_time: str = ""
    reply_content: str = ""
    like_count: int = 0
