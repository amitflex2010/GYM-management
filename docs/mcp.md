# Gym MCP server

The API serves the [Model Context Protocol](https://modelcontextprotocol.io) at `/mcp`
(Streamable HTTP, stateless). Locally: `http://localhost:5173/mcp` or `http://localhost:8010/mcp`.

## Connecting

0. **AI access is off by default.** Owners always have it. For anyone else, an owner turns it on
   under **Staff**, open the person, **AI access**. Without it the menu item is hidden and the
   server refuses tokens. Turning it off ends that person's tokens at once.
1. Sign in to the web app, open **AI access**, and create a token. It is shown once.
2. Give the client the address and the header `Authorization: Bearer <token>`. For Claude Code:

   ```
   claude mcp add --transport http gymflow http://localhost:5173/mcp --header "Authorization: Bearer <token>"
   ```

The token **is** the staff member, in one gym. Keep it like a password, and remember that what the
tools return is sent to the AI provider behind the client.

## Rules

* Every call is checked against what the person may do **at that moment**. Removing a role,
  deactivating the account or suspending the gym takes effect at once.
* Tokens last 1 to 90 days (30 by default), five active per person. They stop working when
  revoked, expired or after a password change. Owners and gym-wide admins see and revoke all.
* Read-only unless "Allow booking and cancelling classes" was ticked.
* **Changes take two calls.** The first saves nothing and returns a summary and a
  `confirmation_code`; the second, with the same arguments and the code, does it. The code works
  once, for five minutes, for that token. A server cannot know whether a person agreed: the
  client must ask them. The write tools are annotated so clients can require approval.
* 60 calls a minute per token. Every tool call is recorded with the person, the tool, the ids and
  dates given and the outcome; search text and names are not. Requests refused before a tool runs
  (bad token, malformed arguments) appear only in the server log.
* Results leave out addresses, documents, notes, health and workout records, and full phone
  numbers. Names are typed by people, so clients should treat them as data, not instructions.
* The server answers only to the host names in `GYMFLOW_MCP_ALLOWED_HOSTS`
  (default `localhost:*,127.0.0.1:*`) and refuses browser cross-origin requests. A client that reaches the API under another name (another
  container, a real domain) needs that name added.

## Tool catalogue

| Tool | Changes data | Needs | Returns |
| --- | --- | --- | --- |
| `get_my_access` | no | any staff | gym, today, your roles and branches |
| `find_members` | no | see members | matches with last four phone digits |
| `get_membership_status` | no | see members | memberships, may train now |
| `get_attendance_summary` | no | see attendance | counts for a day and the week |
| `get_member_visits` | no | see members and attendance | recent check-ins |
| `list_classes` | no | see the timetable, or own classes | sessions with places taken |
| `get_class_roster` | no | see the class, or own class | bookings and waitlist |
| `get_outstanding_dues` | no | see billing | who owes what |
| `get_member_counts` | no | see members | total, by status, by home branch (within your branches) |
| `list_my_members` | no | trainer: assigned members | your own members only |
| `get_my_summary` | no | member portal | your own membership, dues, last visit |
| `get_my_visits` | no | member portal | your own check-ins |
| `get_my_bookings` | no | member portal | your own upcoming bookings |
| `list_bookable_classes` | no | member portal | home-branch classes, and why one cannot be booked |
| `book_my_class` | **yes** | member portal | preview, then your own booking or waitlist place |
| `cancel_my_booking` | **yes** | member portal | preview, then your own booking cancelled |
| `book_class` | **yes** | book classes | preview, then booking or waitlist place |
| `cancel_booking` | **yes** | book classes | preview (says if late), then cancelled |

Not offered on purpose: payments, refunds, membership changes, member registration or editing,
check-in, staff and settings, and anything about workouts or measurements.

The last six rows are the member tools. They take no member argument: the member is always the
signed-in person, so a member cannot name or reach anyone else. They exist for the in-app
assistant, which any signed-in person may use; access tokens (the `/mcp` endpoint) are still
issued to staff only.
