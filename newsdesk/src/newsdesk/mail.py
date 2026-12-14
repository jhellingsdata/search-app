"""Sending the digest with Amazon SES. Addresses live in SSM Parameter Store, never in the repo."""

from dataclasses import dataclass

from newsdesk.digest import Digest, render_html, render_text


@dataclass(frozen=True)
class MailConfig:
    sender: str  # e.g. "ECO Newsdesk <digest@newsdesk.economicsobservatory.com>"
    recipients_parameter: str  # SSM parameter: comma-separated addresses
    reply_to_parameter: str  # SSM parameter: one address


def _parameter(ssm, name: str) -> str:
    return ssm.get_parameter(Name=name)["Parameter"]["Value"]


def send_digest(ses, ssm, config: MailConfig, digest: Digest) -> str:
    """Send the digest to the recipients in SSM. Returns SES's message ID."""
    recipients = [address.strip() for address in _parameter(ssm, config.recipients_parameter).split(",") if address.strip()]
    if not recipients:
        raise ValueError(f"No recipients in SSM parameter {config.recipients_parameter}")
    response = ses.send_email(
        FromEmailAddress=config.sender,
        Destination={"ToAddresses": recipients},
        ReplyToAddresses=[_parameter(ssm, config.reply_to_parameter).strip()],
        Content={
            "Simple": {
                "Subject": {"Data": digest.subject, "Charset": "UTF-8"},
                "Body": {
                    "Html": {"Data": render_html(digest), "Charset": "UTF-8"},
                    "Text": {"Data": render_text(digest), "Charset": "UTF-8"},
                },
            }
        },
    )
    return response["MessageId"]
