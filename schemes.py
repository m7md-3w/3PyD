from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict ,Field
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

class Config(BaseModel):
    last_theme: str
    
class AppOpts(BaseModel):
    url_entry    : str | None = None
    output_entry : str        = "3PyD-Downloads"

    list_start : int | str  | None = None
    list_end   : int | str | None  = None
    list_items : str | None        = None
    
    is_embed_metadata : bool       = False
    meta_genre_entry  : str | None = None
    meta_artist_entry : str | None = None
    meta_album_entry  : str | None = None
    
    audio_quality : float | None = None
    audio_format  : str | None   = None
    audio_only    : bool         = True
    is_mono       : bool         = False
    is_lyric      : bool         = False

    video_container : str | None = None
    
    global_logger : bool = True
    save_into     : str | None = None   # existing folder name inside output_entry; None = new folder

class CardData(BaseModel):
    model_config = ConfigDict(extra="ignore")   # old/unknown keys don't break loading
    id         : str
    title      : str
    description: str
    status     : str
    color      : str
    config     : AppOpts | None = None
    files      : list[str] = []    # files this job produced or found already downloaded
    show_save  : bool = False      # show the "Save to device" button