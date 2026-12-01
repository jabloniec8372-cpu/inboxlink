"""Provider registry."""

from .gmail import GmailProvider
from .icloud import ICloudProvider
from .outlook import OutlookProvider

PROVIDERS = {
    "outlook": OutlookProvider,
    "gmail": GmailProvider,
    "icloud": ICloudProvider,
}

__all__ = ["PROVIDERS", "OutlookProvider", "GmailProvider", "ICloudProvider"]
