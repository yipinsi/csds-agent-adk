from pydantic import BaseModel
from typing import Optional
import datetime

class UserFeedbackDetailsInput(BaseModel):
    mcvis_id: Optional[str] = ""
    request_id: Optional[str] = ""
    svoc_id: Optional[str] = ""
    session_id: Optional[str] = ""
    store_id: Optional[str] = ""
    zip_code: Optional[str] = ""
    device_type: Optional[str] = ""
    language_code: Optional[str] = ""
    page_type: Optional[str] = ""
    referrer_page: Optional[str] = ""
    item_id: Optional[str] = ""
    last_updated: Optional[datetime.datetime] = None
    received_timestamp: Optional[str] = None
    user_question: Optional[str] = ""
    summary_answer: Optional[str] = ""
    output_details: Optional[str] = ""
    feedback_type: Optional[str] = ""
    feedback_message: Optional[str] = ""
    feedback_aspects: Optional[str] = ""
    feedback_source: Optional[str] = ""
    maa_variant_name: Optional[str] = ""
    model_name: Optional[str] = ""
    customer_type: Optional[str] = ""