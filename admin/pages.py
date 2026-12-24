"""Public sign-in form and the authenticated navigation shell."""
NAVIGATION = {
    "channels": ("Channels", "M3 5h18v13H3zM8 21h8M12 18v3M10 9l4 2.5-4 2.5z"),
    "guide": ("TV Guide", "M3 5h18v16H3zM3 10h18M3 15h18M9 10v11M7 3v4M17 3v4"),
    "library": ("Library", "M4 4v16M8 4v16M12 4v16M16 4l4 16"),
    "downloads": ("Downloads", "M12 3v12M6 9l6 6 6-6M4 16v5h16v-5"),
    "settings": ("Settings", "M3 7h5m4 0h9M3 17h9m4 0h5M8 5h4v4H8zM12 15h4v4h-4z"),
    "dashboard": ("Dashboard", "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"),
    "setup": ("Setup", "M4 6h16M4 12h16M4 18h16M8 4v4M16 10v4M10 16v4"),
}

BRAND = '<strong class="brand"><span aria-hidden="true">▶</span>YouTV</strong>'


def page(authenticated, setup):
    if authenticated:
        links = "".join(
            f'<a href="#{key}"><svg viewBox="0 0 24 24" aria-hidden="true">'
            f'<path d="{icon}"/></svg>{title}</a>'
            for key, (title, icon) in NAVIGATION.items())
        content = f"""<header class="topbar">
            <button id="menu" aria-controls="sidebar" aria-expanded="false" aria-label="Menu">☰</button>
            <a class="home" href="#channels">{BRAND}</a>
            <label class="search"><svg viewBox="0 0 24 24" aria-hidden="true">
                <circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/></svg>
                <input type="search" id="search" placeholder="Search Channels" aria-label="Search Channels"></label>
            <button id="accent" title="Toggle accent color" aria-label="Gold accent" aria-pressed="false">◐</button>
            <a href="#settings" aria-label="Settings" title="Settings">⚙</a>
            <button id="help" aria-label="Help" title="Help">?</button></header>
            <aside id="sidebar"><nav>{links}</nav>
            <button id="logout" class="secondary">Sign out</button></aside>
            <main><div class="toolbar"><h1></h1><div id="tools"></div></div>
            <p id="application" role="status"></p><div id="content"></div></main>
            <dialog id="shortcuts"><h2>Keyboard shortcuts</h2>
            <p>Press / to search Channels by name or number.</p>
            <p>Press Escape to close the menu or clear your search.</p>
            <form method="dialog"><button>Close</button></form></dialog>"""
    else:
        action = "setup" if setup else "login"
        title = "Create administrator" if setup else "Sign in"
        hint = ("Choose a password of at least 12 characters for your household administrator."
                if setup else "Enter your administrator password.")
        autocomplete = "new-password" if setup else "current-password"
        content = f"""<form id="access" data-action="{action}" method="post">
            {BRAND}<h1>{title}</h1><p>{hint}</p>
            <label>Password<input type="password" name="password" required
                minlength="12" maxlength="256" autocomplete="{autocomplete}" autofocus></label>
            <button>{title}</button><div role="alert"></div></form>"""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>YouTV</title><link rel="stylesheet" href="/static/admin.css">
        <script type="module" src="/static/app.js"></script></head>
        <body>{content}</body></html>""".encode()
