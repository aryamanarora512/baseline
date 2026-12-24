"""Password resets without email. Accounts in the Mac app exist only on this Mac, so instead
of sending the reset link, this opens it in the person's browser. The link is the same signed,
three-hour, single-use one, and whoever can use this Mac account can already read the database."""

import re
import subprocess

from django.core.mail.backends.base import BaseEmailBackend

LINK = re.compile(r"http://127\.0\.0\.1:\d+/reset-password/[A-Za-z0-9_/=-]+")


class OpenInBrowser(BaseEmailBackend):
    def send_messages(self, messages) -> int:
        opened = 0
        for message in messages:
            link = LINK.search(message.body)
            if link:
                subprocess.run(["/usr/bin/open", link.group(0)], check=False, timeout=10)
                opened += 1
        return opened
