# Reminders and automation

## What is automated

| Message | Sent when | Again | Switched on by |
| --- | --- | --- | --- |
| Membership ending | the chosen days before the end date (default 7 and 1), unless renewed | once per point | owner or admin |
| Payment due | an invoice has been unpaid for the grace period (default 3 days) | every 7 days | owner or admin |
| Class reminder | within 24 hours of the start | once per booking | owner or admin |
| Waitlist place | a waiting member is moved into the class | once per booking | with class reminders |
| Class cancelled | an upcoming class is cancelled | once per booking | with class reminders |

Everything is off until a gym switches it on under **Reminders**. Messages go only between 09:00
and 20:00 by the gym's clock, only to members with an email address who are not archived, and not
to members whose "Email reminders" box has been cleared.

Not built: follow-up tasks for staff, appointment reminders (GymFlow has no appointments yet),
WhatsApp and SMS.

## Who does what

* **n8n decides when.** Its three workflows call one endpoint on a schedule.
* **GymFlow decides who and what**, and sends the email. No member data reaches n8n; it gets back
  counts only.
* Nothing else depends on n8n. If it is stopped, reminders wait and everything else works.

`POST /api/v1/automation/run` with `{"kind": "membership_expiry" | "payment_due" | "class"}` and
`Authorization: Bearer <AUTOMATION_KEY>`. The endpoint is closed while the key is empty or shorter
than 32 characters.

## Trying it locally

1. In `.env` set `AUTOMATION_KEY` (make one with
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`), `SMTP_HOST=mailpit`,
   `SMTP_PORT=1025`, `SMTP_STARTTLS=false` and `EMAIL_FROM=gymflow@example.test`.
2. `docker compose --profile automation up -d`
3. Switch a reminder on under **Reminders**.
4. Open n8n at http://localhost:5680 (it asks you to create a local owner account), open a
   workflow and use **Run now**, or wait for its schedule. Read the mail at
   http://localhost:8027.

The workflows in `n8n/workflows/` are imported the first time n8n starts. To load them again after
changing the files, run
`docker compose exec n8n rm /home/node/.n8n/gymflow-imported` and
`docker compose restart n8n`. This replaces edits made to those three workflows inside n8n.

## Real email

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `EMAIL_FROM` for your provider
(STARTTLS). Invitations and password resets are then emailed too. Set up SPF and DKIM for the
sending domain, and tell members that you will email them.

## Failures and duplicates

* Each occasion has a key that is stored once, so repeated or overlapping runs send nothing twice.
* A failed send is tried again after 5, 15, 60 and 240 minutes, then marked failed. A refused
  address fails at once. Owners and admins can press **Retry**.
* Before sending, GymFlow checks that the message is still due (not paid, renewed, cancelled or
  opted out since).
* If the server stops in the middle of a send, the message is marked failed ("interrupted") and is
  not resent by itself, because it may have left.
* "Sent" means the mail server accepted it. Bounces are not tracked.
* At most 200 messages per run; the rest go on the next run.
* The **Reminders** screen shows each message and when the scheduler last ran. n8n's executions
  list shows each run; a run with failed messages is marked as an error there.

## Adding WhatsApp or SMS later

`notifications.run` takes the function that sends, and each message records its `channel`. A new
channel needs: a sender, the member's consent for it, the provider's approved message templates,
and a delivery status from the provider if it offers one.
