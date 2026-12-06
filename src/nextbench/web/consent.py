"""Server-rendered OAuth consent pages, styled to match the Nextbench app.

The pages load only same-origin CSS and JS (no inline script or style), so the
consent route's strict Content-Security-Policy stays intact.
"""

import html
from urllib.parse import urlsplit

# What each scope lets a connected app do, in the order a person should weigh it.
PERMISSIONS = (
    (
        "portfolio:read",
        "Read your portfolio",
        "Projects, next steps, weekly goals and portfolio settings.",
        False,
    ),
    (
        "portfolio:write",
        "Create and edit",
        "Add and change projects, steps and goals, reorder them, carry goals "
        "forward, and change portfolio settings such as the time zone.",
        False,
    ),
    (
        "portfolio:delete",
        "Delete content",
        "Permanently remove projects, steps and weekly goals.",
        True,
    ),
    (
        "portfolio:import",
        "Replace everything from a backup",
        "Overwrite your whole portfolio with an imported backup.",
        True,
    ),
    (
        "offline_access",
        "Stay connected",
        "Keep access without asking again for up to 90 days, until you "
        "disconnect it in Settings.",
        False,
    ),
)

LOGO = (
    '<svg class="logo" viewBox="0 0 1160 1160" aria-hidden="true">'
    '<rect width="1160" height="1160" rx="290" fill="#2b6651"/>'
    '<rect x="109" y="247.5" width="942" height="242" rx="121" fill="#bd772e"/>'
    '<path d="M910 311.5l56 56-59 59" fill="none" stroke="#f6f6f0" '
    'stroke-width="39" stroke-linecap="round" stroke-linejoin="round"/>'
    '<rect x="110" y="549.5" width="744" height="166" rx="83" fill="#f6f6f0"/>'
    '<rect x="109" y="769.5" width="539" height="143" rx="71.5" fill="#f6f6f0"/>'
    "</svg>"
)


def page(title, body):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#285e4c">
<title>{html.escape(title)} · Nextbench</title>
<link rel="stylesheet" href="/oauth/consent.css"></head><body>
<header class="top">{LOGO}<strong>Nextbench</strong>
<span class="divider">/</span><span>Connect an app</span></header>
<main class="card">{body}</main></body></html>"""


def consent_page(record, account, request_id, csrf):
    e = html.escape
    name = e(record["client_name"])
    redirect = urlsplit(record["redirect_uri"])
    # URL client IDs are fetched from that host; registered names are self-chosen.
    client = urlsplit(record["client_id"])
    origin = (
        f'<span class="muted">Identified by {e(client.netloc)}</span>'
        if client.scheme == "https"
        else '<span class="muted">Name provided by the app</span>'
    )
    scopes = set(record["scope"].split())
    items = "".join(
        f'<li class="{"danger" if danger else ""}"><strong>{label}</strong>'
        f"<span>{detail}</span></li>"
        for scope, label, detail, danger in PERMISSIONS
        if scope in scopes
    )
    owner = account.get("display_name") or account.get("email") or "you"
    signed_in = (
        f' <span class="muted">Signed in as {e(account["email"])}</span>'
        if account.get("email") and account.get("email") != owner
        else ""
    )
    warning = (
        '<p class="warning"><strong>Local application.</strong> This app '
        "receives its approval on your own device. Another program on this "
        "device could claim this callback, so only continue if you started "
        "this connection.</p>"
        if redirect.scheme == "http"
        else ""
    )
    return page(
        f"Connect {record['client_name']}",
        f"""<p class="eyebrow">Access request</p>
<h1><span class="app">{name}</span> wants to connect to your portfolio</h1>
<dl class="facts">
<div><dt>App</dt><dd>{name}{origin}</dd></div>
<div><dt>Portfolio</dt><dd>{e(owner)}’s portfolio{signed_in}</dd></div>
<div><dt>Returns to</dt><dd><strong>{e(redirect.netloc or redirect.scheme)}</strong>
<code>{e(record["redirect_uri"])}</code></dd></div>
</dl>{warning}
<h2>It will be able to</h2><ul class="permissions">{items}</ul>
<p class="never">It can’t see or change your sign-in, API keys or other connected
apps. You can disconnect it at any time from Settings → Connected tools.</p>
<form id="consent" class="actions">
<button class="primary" name="approve" value="yes">Allow access</button>
<button name="approve" value="no">Decline</button></form>
<p id="message" class="status" role="status" aria-live="polite"></p>
<div id="data" data-request="{e(request_id, quote=True)}"
     data-csrf="{csrf}"></div>
<script src="/oauth/consent.js"></script>""",
    )


def error_page(status_code):
    if status_code == 401:
        title, text = (
            "Sign in to connect",
            "Your Nextbench session has ended. Sign in, then start the "
            "connection again from the app you were connecting.",
        )
        link = '<a class="button primary" href="/auth/login">Sign in</a>'
    else:
        title, text = (
            "This request has expired",
            "Connection requests last ten minutes and work only once, in the "
            "browser that started them. Start the connection again from the app "
            "you were connecting.",
        )
        link = '<a class="button" href="/">Go to Nextbench</a>'
    return page(
        title,
        f'<p class="eyebrow">Connect an app</p><h1>{title}</h1>'
        f'<p class="lede">{text}</p><div class="actions">{link}</div>',
    )


SCRIPT = """const form = document.getElementById('consent');
const message = document.getElementById('message');
form.addEventListener('submit', async e => {
e.preventDefault(); const d = document.getElementById('data').dataset;
const approve = e.submitter.value;
for (const b of form.querySelectorAll('button')) b.disabled = true;
message.className = 'status';
message.textContent = approve === 'yes' ? 'Connecting…' : 'Declining…';
let r;
try {
r = await fetch('/oauth/consent', {method:'POST', headers:{
'Content-Type':'application/x-www-form-urlencoded','X-CSRF-Token':d.csrf},
body:new URLSearchParams({request_id:d.request,approve})});
} catch { r = null; }
if (r && r.ok) {
message.textContent = approve === 'yes'
? 'Access allowed. Returning you to the app…'
: 'Declined. Returning you to the app…';
location.assign((await r.json()).redirect);
} else if (!r || r.status === 503) {
// Not consumed: network failures and approval rate limits can be retried.
for (const b of form.querySelectorAll('button')) b.disabled = false;
message.className = 'status error';
message.textContent = 'Nextbench could not be reached. Try again in a moment.';
} else {
message.className = 'status error';
message.textContent = 'This request could not be completed. It may have expired. '
+ 'Start the connection again from the app.';
}
});"""

STYLES = """:root{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
color:#20322c;background:#f6f6f0;font-synthesis:none}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;padding:0 16px 48px}
.top{max-width:640px;margin:0 auto;min-height:76px;display:flex;align-items:center;
gap:10px;font-size:13px;color:#546c5e;border-bottom:1px solid #dfe5dc}
.top strong{color:#244936;font-size:16px;letter-spacing:-.03em}
.divider{color:#acbbaf;padding:0 3px}
.logo{width:31px;height:31px;flex-shrink:0}
.card{max-width:640px;margin:32px auto 0;background:#fff;border:1px solid #e1e7df;
border-radius:12px;box-shadow:0 18px 48px #213b2d14;padding:36px 40px}
.eyebrow{margin:0 0 10px;font-size:11px;font-weight:650;letter-spacing:.08em;
text-transform:uppercase;color:#a0652a}
h1{font:400 clamp(28px,5vw,38px)/1.12 Georgia,serif;letter-spacing:-.04em;
margin:0 0 24px;overflow-wrap:anywhere}
h1 .app{color:#285e4c}
h2{font:400 21px/1.2 Georgia,serif;letter-spacing:-.03em;margin:28px 0 12px}
.lede{color:#63776b;font-size:15px;line-height:1.6;margin:0 0 24px}
.facts{margin:0;border:1px solid #e1e8de;border-radius:9px;background:#fbfcf9}
.facts div{display:grid;grid-template-columns:104px 1fr;gap:12px;padding:12px 16px}
.facts div+div{border-top:1px solid #edf1eb}
dt{font-size:12px;font-weight:650;color:#63776b;padding-top:1px}
dd{margin:0;font-size:14px;line-height:1.5;overflow-wrap:anywhere}
dd code{display:block;font-size:12px;color:#63776b;margin-top:2px}
.muted{display:block;font-size:12px;color:#63776b}
.warning{background:#fff2e7;border:1px solid #ead9bf;border-radius:9px;
padding:14px 16px;color:#7d4a31;font-size:13px;line-height:1.55;margin:16px 0 0}
.permissions{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.permissions li{border:1px solid #e1e8de;border-left:3px solid #3b785c;
border-radius:8px;padding:11px 14px;font-size:13px;line-height:1.5;color:#526b5c}
.permissions li.danger{border-left-color:#bd772e;background:#fbf6ea}
.permissions strong{display:block;color:#20322c;font-size:14px}
.permissions .danger strong::after{content:"Can't be undone";margin-left:8px;
font-size:10px;font-weight:650;letter-spacing:.04em;text-transform:uppercase;
color:#a0652a;background:#f4e7cc;border-radius:30px;padding:2px 8px;vertical-align:1px}
.never{font-size:12px;color:#63776b;line-height:1.6;margin:16px 0 0}
.actions{display:flex;gap:10px;margin-top:28px}
button,.button{font:inherit;font-size:14px;font-weight:650;border:1px solid #d7e1d7;
background:#fff;color:#40594c;border-radius:7px;padding:11px 18px;cursor:pointer;
text-decoration:none;text-align:center}
button:hover,.button:hover{background:#eef4ed}
.primary,.primary:hover{background:#2e6c52;border-color:#2e6c52;color:#fff}
.primary:hover{background:#22543e}
button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #b47836;outline-offset:3px}
.status{font-size:13px;color:#526b5c;margin:14px 0 0;min-height:1em}
.status.error{color:#7d4a31}
@media (max-width:560px){body{padding:0 12px 32px}.top{min-height:60px}
.card{margin-top:16px;padding:24px 20px}
.facts div{grid-template-columns:1fr;gap:2px}
.actions{flex-direction:column}.actions>*{width:100%}}
"""
