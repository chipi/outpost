"""Every refusal in this library is a `Refused` with a short `code` a caller and a test can match, and a message that says what and why."""


class Refused(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


class BundleError(Refused):
    """A folder or tar that is not a bundle the lab will take."""


class ResultRefused(Refused):
    """A bundle that is not an acceptable result."""


class ImportRefused(Refused):
    """An import the lab will not do (a key, a clash, a write that failed)."""


class JobRefused(Refused):
    """A job the lab will not make or send."""


class ApprovalRefused(Refused):
    """An approval token the lab will not make or accept (RFC-0057 step 5): malformed, signed with another key, expired, bound to another job, or a key file that fails its checks."""
