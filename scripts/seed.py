"""Seed the knowledge base and create a few demo tickets through the running API.

Usage:  python scripts/seed.py [--base-url http://localhost:8000]
"""

import argparse
import json
import time
import urllib.request

KB = [
    {
        "title": "Refund policy",
        "source": "help-center/refunds",
        "content": (
            "Customers can request a full refund within 30 days of purchase for annual and monthly plans.\n\n"
            "Refunds are issued to the original payment method and take 5-10 business days to appear. "
            "Refunds are processed by the billing team; support agents raise the request on the customer's behalf.\n\n"
            "Duplicate charges are always refunded in full once confirmed."
        ),
    },
    {
        "title": "Resetting your password",
        "source": "help-center/password-reset",
        "content": (
            "To reset your password, go to the sign-in page and click 'Forgot password'. "
            "Enter the email on your account and we will send a reset link valid for 1 hour.\n\n"
            "If the email doesn't arrive within 10 minutes, check your spam folder. "
            "Accounts with two-factor authentication also need the 6-digit code from the authenticator app."
        ),
    },
    {
        "title": "Shipping times and tracking",
        "source": "help-center/shipping",
        "content": (
            "Standard shipping takes 3-5 business days within the UK and 7-14 business days internationally. "
            "Express shipping takes 1-2 business days in the UK.\n\n"
            "A tracking link is emailed as soon as the order leaves the warehouse. "
            "Orders placed after 2pm ship the next business day."
        ),
    },
    {
        "title": "Changing your subscription plan",
        "source": "help-center/plans",
        "content": (
            "You can upgrade or downgrade from Settings > Billing > Change plan. Upgrades take effect immediately "
            "and are pro-rated. Downgrades take effect at the end of the current billing period."
        ),
    },
    {
        "title": "Two-factor authentication",
        "source": "help-center/2fa",
        "content": (
            "Turn on two-factor authentication (2FA) from Settings > Security > Two-factor authentication. "
            "Scan the QR code with an authenticator app such as Google Authenticator or 1Password.\n\n"
            "If you lose your phone, sign in with one of the 10 backup codes shown when you enabled 2FA. "
            "If you have no backup codes, the support team can reset 2FA after verifying your identity."
        ),
    },
    {
        "title": "Cancelling your subscription",
        "source": "help-center/cancel",
        "content": (
            "Cancel any time from Settings > Billing > Cancel subscription. You keep access until the end of the "
            "period you have paid for, and you won't be charged again.\n\n"
            "Your data is kept for 90 days after cancellation, so you can reactivate without losing anything."
        ),
    },
    {
        "title": "Exporting your data",
        "source": "help-center/export",
        "content": (
            "Export reports as CSV or PDF from any report page using the Export button in the top-right corner. "
            "Admins can export all workspace data from Settings > Data > Export workspace; the download link "
            "is emailed within 15 minutes."
        ),
    },
]

TICKETS = [
    {"customer_email": "sam@example.com", "customer_name": "Sam", "subject": "Can't reset my password",
     "body": "I clicked forgot password but never got the email. What should I do?"},
    {"customer_email": "alex@example.com", "customer_name": "Alex", "subject": "Charged twice this month",
     "body": "I was double charged for my subscription in November. This is unacceptable, I want a refund."},
    {"customer_email": "jo@example.com", "customer_name": "Jo", "subject": "Where is my order?",
     "body": "I ordered 3 days ago with standard shipping. When will it arrive and how do I track it?"},
    {"customer_email": "kim@example.com", "customer_name": "Kim", "subject": "Dashboard down",
     "body": "Your whole dashboard is down for our team, we get a 500 error on every page. Outage?"},
    {"customer_email": "lee@example.com", "customer_name": "Lee", "subject": "Feature idea",
     "body": "Love the product! It would be great to export reports as CSV."},
    {"customer_email": "maria@example.com", "customer_name": "Maria", "subject": "Lost my phone",
     "body": "I got a new phone and can't get my 2FA codes anymore. How do I get back into my account?"},
    {"customer_email": "tom@example.com", "customer_name": "Tom", "subject": "How do I cancel?",
     "body": "We're moving to another tool. How do I cancel, and will we be charged again?"},
    {"customer_email": "priya@example.com", "customer_name": "Priya", "subject": "Upgrade question",
     "body": "If I upgrade to the bigger plan today, when does it take effect and do I pay the full price?"},
    {"customer_email": "ben@example.com", "customer_name": "Ben", "subject": "International delivery",
     "body": "How long does shipping take to Germany?"},
    {"customer_email": "sara@example.com", "customer_name": "Sara", "subject": "Hacked account?",
     "body": "Someone changed my account email without me doing it. I think my account was hacked."},
    {"customer_email": "li@example.com", "customer_name": "Li", "subject": "Export all data",
     "body": "As an admin, how can I export all of our workspace data?"},
    {"customer_email": "omar@example.com", "customer_name": "Omar", "subject": "Speak to a manager",
     "body": "I've emailed three times. I want to talk to a manager, not a bot."},
]


def post(base: str, path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"{base}{path}", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--kb-only", action="store_true")
    parser.add_argument("--delay", type=float, default=5.0, help="seconds between tickets")
    args = parser.parse_args()

    for doc in KB:
        print("KB  ", post(args.base_url, "/api/knowledge", doc)["title"])
    if not args.kb_only:
        time.sleep(args.delay * 2)  # let the knowledge base finish indexing first
        for t in TICKETS:
            print("TKT ", post(args.base_url, "/api/tickets", t)["id"], t["subject"])
            time.sleep(args.delay)  # stay under free-tier rate limits


if __name__ == "__main__":
    main()
