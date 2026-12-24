"""Help Center (12 sections), versioned Privacy Policy, Terms of Service,
Contact & Support (persisted tickets + anti-spam), searchable FAQ (14 items),
Data Deletion lifecycle page, and 4-column SaaS footer for NexaDocs.
"""

from __future__ import annotations

import html
import os
from typing import Any, Callable

import streamlit as st

from src.auth.auth_service import AuthService, UserProfile
from src.utils.email_service import check_smtp_status, read_config_value, send_support_email

PRIVACY_POLICY_VERSION = os.getenv("PRIVACY_POLICY_VERSION", "1.0.0")
PRIVACY_EFFECTIVE_DATE = "2026-12-23"
TERMS_VERSION = "1.0.0"


def _operator_name() -> str:
    val = read_config_value("OPERATOR_NAME", "")
    return "" if (val.startswith("[") and val.endswith("]")) else val


def _legal_jurisdiction() -> str:
    val = read_config_value("LEGAL_JURISDICTION", "")
    return "" if (val.startswith("[") and val.endswith("]")) else val

INFO_PAGES: set[str] = {
    "about",
    "help",
    "how_to_use",
    "faq",
    "privacy",
    "terms",
    "data_deletion",
    "contact",
}


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


def _go(
    target: str,
    authenticated: bool,
    start_tour: Callable[[], None],
    sign_out: Callable[[], None],
    *,
    do_rerun: bool = True,
) -> None:
    if target == "__tour__":
        if authenticated:
            start_tour()
        else:
            st.session_state.public_page = "how_to_use"
    elif target == "__signout__":
        sign_out()
        return
    elif target in ("#features", "#how-it-works"):
        st.session_state.public_page = "landing"
        st.session_state.landing_scroll_target = target.lstrip("#")
    elif target in ("Dashboard", "Chat Workspace", "Documents", "Knowledge Base", "Evaluation", "Settings"):
        if authenticated:
            st.session_state.nav_page = target
        else:
            st.session_state.public_page = "signin"
    elif authenticated:
        st.session_state.nav_page = target
    else:
        st.session_state.public_page = target
    if do_rerun:
        st.rerun()


# ---------------------------------------------------------------------------
# 12-Section Help Center Content + Real UI Wireframe Previews
# ---------------------------------------------------------------------------
_HELP_ILLUSTRATIONS: dict[str, str] = {
    "sidebar": (
        '<div style="display:flex;gap:0.5rem;align-items:center;padding:0.75rem 0.9rem;border-radius:10px;background:var(--bg-secondary);border:1px solid var(--border-subtle);font-size:0.76rem;">'
        '<span style="padding:0.26rem 0.55rem;border-radius:6px;background:var(--active-bg);border:1px solid var(--active-bd);color:var(--active-fg);font-weight:700;">Dashboard</span>'
        '<span style="color:var(--text-secondary);">Chat</span>'
        '<span style="color:var(--text-secondary);">Documents</span>'
        '<span style="color:var(--text-secondary);">KB</span>'
        '<span style="color:var(--text-secondary);">Evaluation</span>'
        '<span style="color:var(--text-secondary);">Settings</span>'
        '</div>'
    ),
    "vault": (
        '<div style="display:flex;align-items:center;gap:0.7rem;padding:0.75rem 0.9rem;border-radius:10px;background:var(--bg-secondary);border:1px dashed var(--gold-border);font-size:0.76rem;">'
        '<span style="padding:0.24rem 0.55rem;border-radius:6px;background:var(--bg-card);border:1px solid var(--border-subtle);">report.pdf</span>'
        '<span style="flex:1;height:2px;background:repeating-linear-gradient(90deg,var(--gold) 0 6px,transparent 6px 12px);"></span>'
        '<span style="color:var(--gold);font-weight:700;">Digital Document Vault</span>'
        '</div>'
    ),
    "citations": (
        '<div style="padding:0.7rem 0.9rem;border-radius:10px;background:var(--bg-secondary);border:1px solid var(--border-subtle);font-size:0.76rem;">'
        '<div style="color:var(--text-secondary);margin-bottom:0.35rem;">Answer grounded in retrieved excerpts:</div>'
        '<span class="source-pill">policy.pdf · p.3 <span class="source-score">0.86</span></span> '
        '<span class="source-pill">notes.txt <span class="source-score">0.79</span></span>'
        '</div>'
    ),
    "lamp": (
        '<div style="display:flex;align-items:center;justify-content:space-between;padding:0.7rem 0.9rem;border-radius:10px;background:var(--bg-secondary);border:1px solid var(--border-subtle);font-size:0.76rem;">'
        '<span>Top-right header: <strong>Help (?)</strong> · <strong>Avatar</strong> · <strong>Pull-Cord Lamp</strong></span>'
        '<span class="badge badge-gold">Dark ↔ Light</span>'
        '</div>'
    ),
}

HELP_SECTIONS: list[dict[str, str]] = [
    {
        "num": "01",
        "title": "Getting Started",
        "body": "After signing in, Dashboard gives you an overview of your indexed documents, chunk count, embedding model, LLM availability, and recent chat activity. Use the fixed left sidebar to move between workspaces without reloading models.",
        "cta_label": "Open Dashboard",
        "cta_target": "Dashboard",
        "illustration": "sidebar",
    },
    {
        "num": "02",
        "title": "Creating an Account",
        "body": "Open the Sign Up page from the landing page, enter your full name, valid email address, and a strong password (8+ characters with uppercase, lowercase, and a number). Acknowledge the Privacy Policy version and Terms of Service, then sign in with your credentials.",
        "cta_label": "Go to Create Account",
        "cta_target": "signup",
        "illustration": "",
    },
    {
        "num": "03",
        "title": "Uploading Documents",
        "body": "Open Documents and drag PDF or TXT files directly onto the dashed upload frame—or click Upload to use your device file picker. Multiple files are supported up to 50 MB each. Unsupported extensions, empty files, and spoofed binaries are rejected automatically.",
        "cta_label": "Open Documents",
        "cta_target": "Documents",
        "illustration": "vault",
    },
    {
        "num": "04",
        "title": "Processing Documents",
        "body": "Click Process & Index Documents to run the real backend ingestion pipeline: File selected → Validating → Uploading → Extracting content → Generating embeddings → Indexing → Ready. SHA-256 hashing prevents duplicate uploads of identical files inside your workspace.",
        "cta_label": "Open Documents",
        "cta_target": "Documents",
        "illustration": "vault",
    },
    {
        "num": "05",
        "title": "Using Chat Workspace",
        "body": "Type a natural-language question in Chat Workspace (Shift+Enter adds a newline). NexaDocs embeds your question, retrieves the most relevant chunks from your private vector store, and asks the configured Ollama model to answer using only those excerpts.",
        "cta_label": "Open Chat Workspace",
        "cta_target": "Chat Workspace",
        "illustration": "",
    },
    {
        "num": "06",
        "title": "Understanding Source Citations",
        "body": "Source pills below every AI answer show the exact document name, page number (when extracted from PDF), and cosine similarity score (0.00–1.00). Expand Inspect Retrieved Context to read the raw passage and chunk ID supporting the response.",
        "cta_label": "Open Chat Workspace",
        "cta_target": "Chat Workspace",
        "illustration": "citations",
    },
    {
        "num": "07",
        "title": "Understanding Knowledge Base",
        "body": "Knowledge Base lists every registered document in your isolated workspace with search, file-type filter, status filter, and sorting. Expand any document row to preview stored chunks or permanently remove a document (rebuilding your FAISS index cleanly).",
        "cta_label": "Open Knowledge Base",
        "cta_target": "Knowledge Base",
        "illustration": "",
    },
    {
        "num": "08",
        "title": "Running Evaluation",
        "body": "Evaluation executes a 12-question benchmark suite against your indexed documents to compute real Retrieval Hit Rate, Keyword Coverage, Token F1, and Grounding Score. Charts update only from actual computed results—never fabricated metrics.",
        "cta_label": "Open Evaluation",
        "cta_target": "Evaluation",
        "illustration": "",
    },
    {
        "num": "09",
        "title": "Managing Your Profile",
        "body": "Click your circular initials avatar at the top right or open Settings → Profile to edit your display name, inspect your account email and join date, view recorded policy acceptance timestamps, or tune retrieval Top-K, similarity threshold, chunk size, and overlap under Preferences.",
        "cta_label": "Open Settings",
        "cta_target": "Settings",
        "illustration": "",
    },
    {
        "num": "10",
        "title": "Changing Themes",
        "body": "Grab and pull the hanging gold pendant lamp cord in the top-right corner downward and release to switch smoothly between Dark Mode and Light Mode. Your preference is saved to your account without resetting chat history or reloading models.",
        "cta_label": "Open Dashboard",
        "cta_target": "Dashboard",
        "illustration": "lamp",
    },
    {
        "num": "11",
        "title": "Account Deletion",
        "body": "Open Settings → Profile → Delete Account. You must re-enter your password and tick the explicit confirmation checkbox. Active sessions, user records, uploaded files, FAISS vectors, evaluation runs, and chat history are immediately deleted; a minimal non-PII audit entry is recorded.",
        "cta_label": "View Data Deletion",
        "cta_target": "data_deletion",
        "illustration": "",
    },
    {
        "num": "12",
        "title": "Privacy and Security",
        "body": "Passwords use salted scrypt hashing, sessions store only SHA-256 token hashes, login rate limiting blocks brute-force bursts, and retrieved document text is wrapped inside untrusted-data delimiters to reduce prompt-injection risk. Review the Privacy Policy for full honest disclosures.",
        "cta_label": "Read Privacy Policy",
        "cta_target": "privacy",
        "illustration": "",
    },
]

FAQ_ITEMS: list[tuple[str, str]] = [
    ("What is NexaDocs?", "NexaDocs is a multi-user Retrieval-Augmented Generation (RAG) document workspace that lets you upload PDF and TXT files, index them privately, and ask grounded questions with verifiable source citations."),
    ("How does document Q&A work?", "Uploaded files are extracted, cleaned, split into overlapping chunks, embedded with sentence-transformers (`all-MiniLM-L6-v2`), and stored in your private FAISS vector index. When you ask a question, NexaDocs retrieves the top matching chunks and passes them as untrusted data to the configured LLM."),
    ("Which files are supported?", "Text-based PDF (`.pdf`) and plain-text (`.txt`) files up to 50 MB each. File signatures are checked to reject spoofed executables and binary files disguised as `.txt`."),
    ("How do I upload documents?", "Go to Documents, drag and drop files inside the dashed upload frame (or click Upload to browse), review them in the Digital Document Vault, and click Process & Index Documents."),
    ("Why is processing taking time?", "First-time embedding model initialization downloads or loads `all-MiniLM-L6-v2` into memory (~90 MB), and large PDFs require page-by-page extraction and batch embedding generation. Subsequent page navigation reuses the cached model."),
    ("How do embeddings work?", "Each document chunk and user question is converted into a 384-dimensional normalized vector capturing semantic meaning, allowing FAISS inner-product search to compute exact cosine similarity even when wording differs."),
    ("What does Knowledge Base contain?", "It stores metadata for your registered documents (size, pages, chunk count, upload date, status) and lets you inspect stored text chunks or remove documents cleanly from your index."),
    ("Why can an answer be unavailable?", "Either your knowledge base contains no sufficiently relevant excerpt (NexaDocs abstains instead of inventing facts), or the configured Ollama LLM service is offline/unreachable. Retrieved chunks remain visible when the LLM is unavailable."),
    ("How do citations work?", "Below every generated answer, source pills display the cited filename, page number (for PDFs), and similarity score. Expanding Inspect Retrieved Context shows the exact chunk ID and passage text."),
    ("Can users access each other's documents?", "No. In local mode, every verified user receives an isolated directory, registry, FAISS index, and SQLite rows scoped to their validated `user_id`. The included Supabase SQL migrations enforce Row Level Security (`auth.uid() = owner_id`) and private Storage folder isolation for hosted deployments."),
    ("How can I delete a document?", "Open Documents or Knowledge Base, click Delete on the document card or row, and confirm. NexaDocs removes the document record and rebuilds your FAISS index so deleted chunks cannot appear in future searches."),
    ("How can I delete my account?", "Go to Settings → Profile → Delete Account, re-enter your password, confirm the checkbox, and click Delete My Account. Your account, sessions, files, FAISS index, evaluation runs, and chat history are deleted immediately."),
    ("Where is my information stored?", "In the current local runtime, accounts, session hashes, chat history, tickets, and audit entries live in SQLite (`docurag_auth.db` or `DOCURAG_DB_PATH`), while files/FAISS/eval reports live under `data/users/<user_id>/`. Production Supabase migrations store records in hosted PostgreSQL (`pgvector`) and a private Storage bucket."),
    ("Does the application work when the owner's computer is offline?", "Only when deployed to cloud infrastructure with a hosted database, persistent storage, and a remotely reachable LLM endpoint (see `docs/PRODUCTION_SETUP.md`). A local `localhost` deployment stops when the owner's machine powers off."),
]


def render_help_center(
    authenticated: bool,
    render_hero: Callable[..., None],
    start_tour: Callable[[], None],
    sign_out: Callable[[], None],
) -> None:
    render_hero("book", "Help Center · How to Use NexaDocs", "Search step-by-step guides, explore real UI previews, and jump straight to any workspace feature.")
    c_s, c_t = st.columns([3.4, 1.3], vertical_alignment="center")
    with c_s:
        query = st.text_input("Search Help Center", placeholder="Search guides (e.g., upload, citations, delete, theme)…", label_visibility="collapsed", key="hc_search").strip().lower()
    with c_t:
        if authenticated:
            if st.button("Restart Product Tour", type="primary", icon=":material/explore:", width="stretch", key="hc_tour_btn"):
                start_tour()
                st.rerun()
        else:
            if st.button("Sign In to Start Tour", type="primary", width="stretch", key="hc_signin_btn"):
                st.session_state.public_page = "signin"
                st.rerun()

    matches = [
        sec for sec in HELP_SECTIONS
        if not query or query in sec["title"].lower() or query in sec["body"].lower()
    ]
    st.caption(f"Showing **{len(matches)}** of **{len(HELP_SECTIONS)}** guide sections.")
    if not matches:
        st.info("No matching guides found. Try another keyword or check the FAQ.")
        if st.button("Open FAQ", key="hc_empty_faq"):
            _go("faq", authenticated, start_tour, sign_out)
        return

    cols = st.columns(2)
    for i, sec in enumerate(matches):
        with cols[i % 2]:
            with st.container(border=True):
                ill = _HELP_ILLUSTRATIONS.get(sec["illustration"], "")
                st.markdown(
                    f'<div class="step-num">SECTION {sec["num"]}</div>'
                    f'<div class="feat-title" style="margin-top:0;">{_esc(sec["title"])}</div>'
                    f'<p class="feat-desc" style="margin-bottom:0.65rem;">{_esc(sec["body"])}</p>'
                    f'{ill}',
                    unsafe_allow_html=True,
                )
                if ill:
                    st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
                target = sec["cta_target"]
                disabled_signup = authenticated and target == "signup"
                if not disabled_signup:
                    if st.button(sec["cta_label"], key=f"hc_cta_{sec['num']}", icon=":material/arrow_forward:", width="stretch"):
                        _go(target, authenticated, start_tour, sign_out)


def render_privacy_policy(
    auth: AuthService,
    user: UserProfile | None,
    render_hero: Callable[..., None],
) -> None:
    render_hero(
        "shield",
        "Privacy Policy",
        f"Version {PRIVACY_POLICY_VERSION} · Effective Date: {PRIVACY_EFFECTIVE_DATE}",
    )
    if user is not None:
        acceptances = auth.get_policy_acceptances(user.user_id)
        if acceptances:
            rows = "".join(
                f'<tr><td>{_esc(a["policy_type"])}</td><td class="mono">{_esc(a["policy_version"])}</td><td class="mono">{_esc(a["accepted_at"])}</td></tr>'
                for a in acceptances
            )
            st.markdown(
                '<div class="glass-card"><div class="section-label" style="margin-top:0;">YOUR RECORDED POLICY ACCEPTANCE</div>'
                f'<div class="saas-table-wrap" style="margin:0;"><table class="saas-table"><thead><tr><th>Policy</th><th>Version</th><th>Accepted (UTC)</th></tr></thead><tbody>{rows}</tbody></table></div></div>',
                unsafe_allow_html=True,
            )

    op_name = _operator_name() or "NexaDocs"
    jurisdiction = _legal_jurisdiction() or "applicable local law"
    contact_line = "Contact & Support page"
    with st.container(border=True):
        st.markdown(
            f"**Data Controller:** `{op_name}` · **Privacy Contact:** {contact_line} · **Jurisdiction:** `{jurisdiction}`\n\n"
            "**1. Information Collected**\n"
            "We collect only the information needed to operate your NexaDocs workspace: account details, uploaded documents, derived text/embeddings, chat and evaluation history, workspace preferences, support tickets, and minimal security/audit event logs.\n\n"
            "**2. Account Information**\n"
            "Full name, email address, salted `scrypt` password hash (never plaintext), onboarding status, theme preference, and retrieval settings.\n\n"
            "**3. Document Information**\n"
            "Uploaded PDF/TXT filenames, sizes, SHA-256 hashes, page counts, extracted text chunks, vector embeddings, and indexing status.\n\n"
            "**4. Chat and Evaluation Information**\n"
            "Your submitted questions, generated answers, cited source metadata, retrieved chunk excerpts, and evaluation run summaries.\n\n"
            "**5. Processing Purposes**\n"
            "Authentication, session security, brute-force prevention, document chunking, semantic retrieval, grounded Q&A generation, quality evaluation, and responding to support requests.\n\n"
            "**6. AI and Third-Party Service Providers**\n"
            "- **Embedding model (`sentence-transformers/all-MiniLM-L6-v2`) & FAISS**: Execute on the application host server.\n"
            "- **LLM inference (`OLLAMA_BASE_URL`)**: Questions and retrieved excerpts are sent only to the configured Ollama endpoint. If hosted remotely by the operator, that provider's terms apply.\n"
            "- **Optional Supabase (hosted target)**: When configured by the operator, Supabase Auth, PostgreSQL (`pgvector`), and private Storage process user data under your Supabase project's region and agreement.\n"
            "- **Web Fonts**: Optional Google Fonts stylesheet requests occur only if the visitor's browser has internet access.\n\n"
            "**7. Storage and Retention**\n"
            "Local development stores SQLite (`docurag_auth.db` / `DOCURAG_DB_PATH`) and isolated per-user folders (`data/users/<user_id>/`). Data is retained while your account remains active or until you delete individual documents or your account. **Encrypted-at-rest protection for uploaded text and chats is NOT performed inside the application itself**; operators must enable encrypted disk volumes / database encryption.\n\n"
            "**8. User Access and Correction Rights**\n"
            "You can view and update your full name and preferences in **Settings**, inspect your documents and chunks in **Knowledge Base**, and download evaluation reports as JSON.\n\n"
            "**9. Consent Withdrawal**\n"
            "You may withdraw consent for continued processing by deleting uploaded documents or permanently deleting your account from **Settings → Profile → Delete Account**.\n\n"
            "**10. Account and Data Deletion**\n"
            "Account deletion requires password verification and explicit confirmation, revokes active sessions, deletes database rows, files, FAISS indexes, chat history, and evaluation records, and records a non-PII deletion audit event. Immutable provider backups expire according to your host's retention window.\n\n"
            "**11. Security Practices**\n"
            "Salted `scrypt` password hashing, SHA-256 session token hashes, login rate limiting (5 failures → 15 min cooldown), parameterized SQL, HTML escaping, file-signature validation, untrusted-data prompt framing, and per-user isolation (or PostgreSQL RLS in Supabase mode). No system can guarantee absolute security.\n\n"
            "**12. Incident and Breach Handling**\n"
            "Suspected unauthorized access is contained by revoking sessions and rotating secrets, investigated via minimal non-PII security logs, remediated, and notified according to applicable legal requirements.\n\n"
            "**13. Privacy Contact and Grievance Process**\n"
            f"Submit privacy inquiries or grievances via the {contact_line} (retaining your `NX-` ticket reference).\n\n"
            "**14. Policy Update History**\n"
            f"| Version | Effective Date | Summary |\n| --- | --- | --- |\n| `{PRIVACY_POLICY_VERSION}` | `{PRIVACY_EFFECTIVE_DATE}` | Initial versioned Privacy Policy with registration acknowledgement tracking. |\n\n"
            f"**15. Effective Date**\nEffective as of **{PRIVACY_EFFECTIVE_DATE}**."
        )


def render_terms_of_service(render_hero: Callable[..., None]) -> None:
    render_hero("lock", "Terms of Service", f"Version {TERMS_VERSION} · Effective Date: {PRIVACY_EFFECTIVE_DATE}")
    op_name = _operator_name() or "NexaDocs"
    jurisdiction = _legal_jurisdiction() or "applicable local law"
    contact_line = "Contact & Support page"
    with st.container(border=True):
        st.markdown(
            f"**Service:** `{op_name}` · **Contact:** {contact_line} · **Applicable Jurisdiction:** `{jurisdiction}`\n\n"
            "**1. Acceptance of Terms:** By creating an account or accessing NexaDocs, you agree to these Terms and acknowledge our Privacy Policy.\n\n"
            "**2. Eligibility:** You must be legally permitted to form a binding agreement in your jurisdiction to register an account.\n\n"
            "**3. Account Responsibilities:** Provide accurate registration details and use NexaDocs only for lawful purposes within your assigned workspace.\n\n"
            "**4. Password and Account Security:** Maintain a strong, unique password and notify support if you suspect unauthorized access. Never share persistent session URLs when using \"Keep me signed in\" in single-node Streamlit mode.\n\n"
            "**5. Acceptable Use:** Use NexaDocs to store, search, and query PDF/TXT documents you are authorized to access.\n\n"
            "**6. Prohibited Activities:** Do not attempt cross-user access, reverse-engineer private endpoints, bypass rate limits, upload malware or disguised executables, scrape or overload shared inference servers, or embed prompt-injection payloads intended to compromise the service.\n\n"
            "**7. Uploaded Document Ownership & Permissions:** You retain ownership of documents you upload and confirm that you hold the necessary rights and permissions to process them.\n\n"
            "**8. Copyright and Intellectual Property:** Respect third-party copyrights and proprietary notices. The NexaDocs UI, code, and branding remain the property of their respective owners.\n\n"
            "**9. AI-Generated Answer Limitations:** Outputs generated by language models may contain errors, omissions, or unsupported inferences even when grounded in retrieved context. Verify important information against cited source excerpts before acting on it.\n\n"
            "**10. Service Availability:** NexaDocs is provided \"as is\" without uptime guarantees. Answer generation depends on the configured LLM host remaining reachable.\n\n"
            "**11. Suspension and Account Termination:** Operators may suspend or terminate accounts that violate these Terms or threaten system availability or security.\n\n"
            "**12. Data Deletion:** You may permanently delete your account under **Settings → Profile → Delete Account**. See the **Data Deletion** page for lifecycle details and backup caveats.\n\n"
            "**13. Limitation of Liability:** To the extent permitted by applicable law, the operator is not liable for indirect, incidental, or consequential damages arising from use of the service or reliance on AI-generated outputs.\n\n"
            f"**14. Applicable Law and Dispute Handling:** Governed by the laws of `{jurisdiction}`, subject to mandatory local consumer protections. Disputes should first be raised via the {contact_line}.\n\n"
            f"**15. Contact Information:** `{op_name}` — {contact_line}."
        )


def render_data_deletion_page(
    authenticated: bool,
    render_hero: Callable[..., None],
    start_tour: Callable[[], None],
    sign_out: Callable[[], None],
) -> None:
    render_hero("shield", "Data Deletion & Account Lifecycle", "Clear breakdown of how NexaDocs removes your data when you delete a document or account.")
    with st.container(border=True):
        st.markdown(
            "**10-Step Account Deletion Lifecycle**\n"
            "1. **Verify identity** — You must be signed in and re-enter your current account password.\n"
            "2. **Explicit confirmation** — You must check the permanent-deletion acknowledgement box.\n"
            "3. **Revoke active sessions** — All session tokens for your account are deleted from the `sessions` table.\n"
            "4. **Delete database records** — Your user row cascades deletion across `policy_acceptances`, `chat_messages`, and `evaluation_runs`.\n"
            "5. **Delete stored documents** — All uploaded PDF/TXT files in your isolated workspace folder are removed.\n"
            "6. **Remove vector records & indexes** — Your FAISS `index.faiss`, `chunks.json`, and `document_registry.json` are deleted.\n"
            "7. **Delete chat & evaluation history** — Removed immediately with your user workspace and DB records.\n"
            "8. **Pending processing jobs** — In hosted Supabase mode, cascading foreign keys clear `document_processing_jobs`.\n"
            "9. **Minimal audit log** — A non-PII entry (hashed actor ID, timestamp, status) is written to `account_deletion_audit`.\n"
            "10. **Honest backup note** — Active server records are removed immediately; immutable backups (if enabled by your hosting provider) expire only when that provider's backup retention window elapses.\n\n"
            "If a deletion error ever occurs, retry or reach out via the Contact & Support page."
        )
        c1, c2 = st.columns(2)
        with c1:
            if authenticated:
                if st.button("Go to Settings → Profile", type="primary", icon=":material/settings:", width="stretch", key="dd_go_settings"):
                    st.session_state.nav_page = "Settings"
                    st.rerun()
            else:
                if st.button("Sign In to Manage Your Data", type="primary", width="stretch", key="dd_go_signin"):
                    st.session_state.public_page = "signin"
                    st.rerun()
        with c2:
            if st.button("Contact Support", width="stretch", key="dd_go_contact"):
                _go("contact", authenticated, start_tour, sign_out)


def render_faq_page(
    authenticated: bool,
    render_hero: Callable[..., None],
    start_tour: Callable[[], None],
    sign_out: Callable[[], None],
) -> None:
    render_hero("book", "Frequently Asked Questions", "Accurate answers reflecting how NexaDocs works today and in hosted deployments.")
    q = st.text_input("Search FAQ", placeholder="Search questions (e.g., offline, FAISS, delete, privacy)…", label_visibility="collapsed", key="faq_search").strip().lower()
    items = [(k, v) for k, v in FAQ_ITEMS if not q or q in k.lower() or q in v.lower()]
    st.caption(f"Showing **{len(items)}** of **{len(FAQ_ITEMS)}** FAQ entries.")
    if not items:
        st.info("No matching FAQ entries. Try asking via Contact & Support.")
    else:
        for question, answer in items:
            with st.expander(question, expanded=bool(q)):
                st.markdown(answer)
    if st.button("Still need help? Contact Support", icon=":material/mail:", key="faq_to_contact"):
        _go("contact", authenticated, start_tour, sign_out)


def render_contact_support(
    auth: AuthService,
    user: UserProfile | None,
    render_hero: Callable[..., None],
    render_loader: Callable[[str], None],
    authenticated: bool,
    start_tour: Callable[[], None],
    sign_out: Callable[[], None],
) -> None:
    render_hero("mail", "Contact & Support", "Have a question or need help? Send us a message and receive a ticket reference.")
    smtp_status = check_smtp_status()
    if not (smtp_status.get("support_email_configured") and smtp_status.get("smtp_configured")):
        st.warning(
            "Support email delivery is currently unavailable. Your request can still be submitted and saved."
        )

    # One-time confirmation banner (cleared on next navigation or refresh)
    flash = st.session_state.pop("sup_submit_flash", None)
    if isinstance(flash, tuple) and len(flash) == 2:
        level, flash_msg = flash
        if level == "success":
            st.success(flash_msg)
        elif level == "warning":
            st.warning(flash_msg)
        else:
            st.error(flash_msg)

    nonce = int(st.session_state.get("sup_form_nonce", 0))
    with st.form(f"support_ticket_form_{nonce}"):
        em = st.text_input("Your email address", value=user.email if user else "", placeholder="you@example.com", key=f"sup_email_{nonce}")
        subj = st.text_input("Subject", placeholder="Briefly describe your request (3–160 characters)", key=f"sup_subj_{nonce}")
        msg = st.text_area("Message", placeholder="Share details so we can help (10–4,000 characters)…", height=140, key=f"sup_msg_{nonce}")
        # Invisible anti-bot honeypot (CSS hides .hp-wrap; real users leave blank)
        st.markdown('<div class="hp-marker"></div>', unsafe_allow_html=True)
        hp = st.text_input("Leave this field blank", value="", key=f"sup_hp_{nonce}")
        sent = st.form_submit_button("Submit Support Request", type="primary", icon=":material/send:", width="stretch")

    if sent:
        loader = st.empty()
        with loader.container():
            render_loader("Submitting your support request...")
        ok, info_msg, ticket_ref = auth.create_support_ticket(
            em,
            subj,
            msg,
            user_id=user.user_id if user else None,
            honeypot=hp,
        )
        if ok and ticket_ref:
            email_ok, email_status, email_msg = send_support_email(
                ticket_ref=ticket_ref,
                sender_email=em,
                subject=subj,
                message=msg,
            )
            loader.empty()
            # Clear the form fields and show a one-time confirmation without displaying ticket history
            st.session_state["sup_form_nonce"] = nonce + 1
            if email_ok and email_status == "sent":
                st.session_state["sup_submit_flash"] = (
                    "success",
                    f"Your support request has been submitted successfully. Thank you for contacting NexaDocs. Reference: `{ticket_ref}`",
                )
            elif email_status in ("smtp_not_configured", "not_configured"):
                st.session_state["sup_submit_flash"] = (
                    "warning",
                    f"Support email delivery is currently unavailable. Your request has been submitted and saved. Reference: `{ticket_ref}`",
                )
            else:
                st.session_state["sup_submit_flash"] = (
                    "error",
                    f"{email_msg} Reference: `{ticket_ref}`",
                )
            st.rerun()
        else:
            loader.empty()
            st.error(info_msg)

    st.markdown('<div class="section-label" style="margin-top:1rem;">Quick FAQ</div>', unsafe_allow_html=True)
    for question, answer in FAQ_ITEMS[:4]:
        with st.expander(question):
            st.markdown(answer)
    if st.button("Browse All 14 FAQ Entries", key="sup_all_faq"):
        _go("faq", authenticated, start_tour, sign_out)


def render_about_page(render_hero: Callable[..., None]) -> None:
    render_hero("logo", "About NexaDocs", "Your documents. Your knowledge. Intelligently connected.")
    st.markdown(
        '<div class="glass-card">'
        '<p style="color:var(--text-primary);line-height:1.65;margin-top:0;">'
        'NexaDocs is a document-based AI question-answering application built with <strong>Retrieval-Augmented Generation (RAG)</strong> '
        'using <strong>Python</strong> and <strong>Streamlit</strong>. Users can upload and process PDF and TXT documents, '
        'search relevant passages with semantic similarity, and ask natural-language questions answered with source citations.</p>'
        '<p style="color:var(--text-secondary);line-height:1.65;">'
        'Cloud deployments use <strong>Supabase Authentication</strong> and <strong>PostgreSQL</strong> with <strong>pgvector</strong> '
        'for vector similarity search, paired with the <strong>Google Gemini API</strong> for AI-generated responses. '
        'Private storage and Row Level Security enforce user-specific document access and strict data isolation, '
        'while local SQLite, FAISS, and Ollama fallbacks remain available for offline development.</p>'
        '<div style="display:flex;flex-wrap:wrap;gap:0.75rem;margin-top:1.15rem;">'
        '<a class="nexa-anchor-btn" href="https://rag-nexadocs.streamlit.app/" target="_blank" rel="noopener noreferrer" '
        'style="background:#C6A15B;border-color:#A98543;color:#101010 !important;font-weight:700;">Live Demo ↗</a>'
        '<a class="nexa-anchor-btn" href="https://github.com/prathyushcm/NexaDocs" target="_blank" rel="noopener noreferrer">'
        'GitHub Source Code ↗</a>'
        '</div>'
        '</div>',
        unsafe_allow_html=True,
    )


def render_info_page(
    page_key: str,
    *,
    authenticated: bool,
    auth: AuthService,
    user: UserProfile | None,
    render_hero: Callable[..., None],
    render_loader: Callable[[str], None],
    start_tour: Callable[[], None],
    sign_out: Callable[[], None],
) -> None:
    if authenticated:
        if st.button("← Back to Dashboard", key=f"info_back_{page_key}"):
            st.session_state.nav_page = "Dashboard"
            st.rerun()

    if page_key == "about":
        render_about_page(render_hero)
    elif page_key in ("help", "how_to_use"):
        render_help_center(authenticated, render_hero, start_tour, sign_out)
    elif page_key == "faq":
        render_faq_page(authenticated, render_hero, start_tour, sign_out)
    elif page_key == "privacy":
        render_privacy_policy(auth, user, render_hero)
    elif page_key == "terms":
        render_terms_of_service(render_hero)
    elif page_key == "data_deletion":
        render_data_deletion_page(authenticated, render_hero, start_tour, sign_out)
    elif page_key == "contact":
        render_contact_support(auth, user, render_hero, render_loader, authenticated, start_tour, sign_out)


# ---------------------------------------------------------------------------
# Footer: Full 4-Column on Landing/Public, Compact Legal+FAQ Inside App
# ---------------------------------------------------------------------------
_LINKEDIN_ATTRIBUTION_HTML = (
    '<div class="nexa-dev-attr">'
    '<a href="https://www.linkedin.com/in/prathyush-cm-6208b0320/" '
    'target="_blank" rel="noopener noreferrer">Developed by Prathyush</a>'
    '</div>'
)


def render_footer(
    *,
    authenticated: bool,
    start_tour: Callable[[], None],
    sign_out: Callable[[], None],
) -> None:
    st.markdown('<div class="nexa-footer-wrap"></div>', unsafe_allow_html=True)

    if authenticated:
        # Compact authenticated footer: Privacy Policy, Terms of Service, FAQ only
        _, c_priv, c_terms, c_faq, _ = st.columns([1.4, 1.0, 1.0, 0.7, 1.4], vertical_alignment="center")
        for col, label, target in (
            (c_priv, "Privacy Policy", "privacy"),
            (c_terms, "Terms of Service", "terms"),
            (c_faq, "FAQ", "faq"),
        ):
            with col:
                st.markdown('<div class="footer-compact-marker"></div>', unsafe_allow_html=True)
                st.button(
                    label,
                    key=f"ftr_auth_compact_{target}",
                    width="stretch",
                    on_click=_go,
                    args=(target, authenticated, start_tour, sign_out),
                    kwargs={"do_rerun": False},
                )
        st.markdown(
            '<div class="nexa-footer-copy">© 2026 NexaDocs · Your documents. Your knowledge. Intelligently connected.</div>'
            f'{_LINKEDIN_ATTRIBUTION_HTML}',
            unsafe_allow_html=True,
        )
        return

    # Full 4-column footer on public landing & unauthenticated pages
    c1, c2, c3, c4 = st.columns(4)
    groups: list[tuple[Any, str, list[tuple[str, str]]]] = [
        (c1, "PRODUCT", [("About NexaDocs", "about"), ("Features", "#features"), ("How It Works", "#how-it-works")]),
        (c2, "HELP", [("How to Use NexaDocs", "how_to_use"), ("Product Tour", "__tour__"), ("FAQ", "faq"), ("Contact & Support", "contact")]),
        (c3, "LEGAL", [("Privacy Policy", "privacy"), ("Terms of Service", "terms"), ("Data Deletion", "data_deletion")]),
        (c4, "ACCOUNT", [("Sign In", "signin"), ("Create Account", "signup")]),
    ]

    for col, heading, items in groups:
        with col:
            st.markdown(f'<div class="footer-col-marker"></div><div class="footer-heading">{heading}</div>', unsafe_allow_html=True)
            for idx, (label, target) in enumerate(items):
                btn_key = f"ftr_pub_{heading.lower()}_{idx}"
                st.button(
                    label,
                    key=btn_key,
                    width="stretch",
                    on_click=_go,
                    args=(target, authenticated, start_tour, sign_out),
                    kwargs={"do_rerun": False},
                )

    st.markdown(
        '<div class="nexa-footer-copy">© 2026 NexaDocs · Your documents. Your knowledge. Intelligently connected.</div>'
        f'{_LINKEDIN_ATTRIBUTION_HTML}',
        unsafe_allow_html=True,
    )
