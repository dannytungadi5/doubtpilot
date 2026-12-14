"""Configuration: environment with safe defaults. No secrets needed for mock mode."""
import os
from dataclasses import dataclass

@dataclass
class Config:
    mailbox_source: str = "mock"
    mock_maildir: str = "tests/fixtures/maildir"
    imap_host: str = ""
    imap_user: str = ""
    imap_password: str = ""
    imap_port: int = 993
    imap_ssl: bool = True
    imap_folder: str = "INBOX"
    imap_max: int = 50
    extractor: str = "rules"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    amount_spike_factor: float = 3.0
    vendor_blocklist: str = ""
    dry_run: bool = True
    poll_interval: int = 60
    settle: float = 0.3
    approval_timeout: float = 86400.0
    max_retries: int = 2
    retry_backoff: float = 0.2
    fault_inject: str = ""
    max_messages: int = 500
    max_errors: int = 5
    max_cost: float = 1.0
    llm_provider: str = "off"
    llm_trace_dir: str = "tests/llm_traces"
    llm_timeout: float = 20.0
    llm_price_in: float = 0.0
    llm_price_out: float = 0.0
    llm_trust_verified: bool = False
    max_llm_calls: int = 50
    stability: bool = True
    seatbelt: bool = True
    second_opinion: bool = True   # one model yes/no per document; on by default, needs a configured model to run
    llm_override: object = None   # tests and tooling can inject a provider object

    @classmethod
    def from_env(cls) -> "Config":
        c = cls()
        c.mailbox_source = os.environ.get("MAILBOX_SOURCE", c.mailbox_source)
        c.mock_maildir = os.environ.get("MOCK_MAILDIR", c.mock_maildir)
        c.imap_host = os.environ.get("IMAP_HOST", "")
        c.imap_user = os.environ.get("IMAP_USER", "")
        c.imap_password = os.environ.get("IMAP_PASSWORD", "")
        pf = os.environ.get("IMAP_PASSWORD_FILE", "")
        if pf and not c.imap_password:
            c.imap_password = open(pf).read().strip()
        c.imap_port = int(os.environ.get("IMAP_PORT", c.imap_port))
        c.imap_ssl = os.environ.get("IMAP_SSL", "true").lower() != "false"
        c.imap_folder = os.environ.get("IMAP_FOLDER", c.imap_folder)
        c.imap_max = int(os.environ.get("IMAP_MAX", c.imap_max))
        c.extractor = os.environ.get("EXTRACTOR", c.extractor)
        c.llm_base_url = os.environ.get("LLM_BASE_URL", "")
        c.llm_api_key = os.environ.get("LLM_API_KEY", "")
        c.llm_model = os.environ.get("LLM_MODEL", "")
        c.amount_spike_factor = float(os.environ.get("AMOUNT_SPIKE_FACTOR", "3.0"))
        c.vendor_blocklist = os.environ.get("VENDOR_BLOCKLIST", "")
        c.dry_run = os.environ.get("DRY_RUN", "true").lower() == "true"
        c.poll_interval = int(os.environ.get("POLL_INTERVAL", "60"))
        c.settle = float(os.environ.get("SETTLE_SECONDS", c.settle))
        c.approval_timeout = float(os.environ.get("APPROVAL_TIMEOUT_S", c.approval_timeout))
        c.max_retries = int(os.environ.get("MAX_RETRIES", c.max_retries))
        c.retry_backoff = float(os.environ.get("RETRY_BACKOFF_S", c.retry_backoff))
        c.fault_inject = os.environ.get("FAULT_INJECT", "")
        c.max_messages = int(os.environ.get("MAX_MESSAGES_PER_RUN", c.max_messages))
        c.max_errors = int(os.environ.get("MAX_ERRORS_PER_RUN", c.max_errors))
        c.max_cost = float(os.environ.get("MAX_COST_USD", c.max_cost))
        c.llm_provider = os.environ.get("LLM_PROVIDER", c.llm_provider)
        c.llm_trace_dir = os.environ.get("LLM_TRACE_DIR", c.llm_trace_dir)
        c.llm_timeout = float(os.environ.get("LLM_TIMEOUT_S", c.llm_timeout))
        c.llm_price_in = float(os.environ.get("LLM_PRICE_IN_PER_1K", c.llm_price_in))
        c.llm_price_out = float(os.environ.get("LLM_PRICE_OUT_PER_1K", c.llm_price_out))
        c.llm_trust_verified = os.environ.get("LLM_TRUST_VERIFIED", "false").lower() == "true"
        c.max_llm_calls = int(os.environ.get("MAX_LLM_CALLS", c.max_llm_calls))
        c.seatbelt = os.environ.get("SEATBELT", "on").lower() != "off"
        c.stability = os.environ.get("STABILITY", "on").lower() != "off"
        c.second_opinion = os.environ.get("SECOND_OPINION", "on").lower() != "off"
        return c
