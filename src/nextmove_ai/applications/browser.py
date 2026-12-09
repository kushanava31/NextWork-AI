"""Isolated Playwright execution for the explicitly authorized fixture origin."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Route, sync_playwright

from .forms import ADAPTERS
from .models import ApplicationError, Control, Form, Preview, Target

_SUBMIT = "button[type=submit], input[type=submit], button:not([type])"
_CHALLENGE = (
    "iframe, input[type=password], input[autocomplete=one-time-code], "
    "[data-captcha], [data-challenge], [data-turnstile], .g-recaptcha, .h-captcha, "
    "dialog[open], [role=alertdialog]"
)
_FIELD = re.compile(r"[A-Za-z0-9_.\[\]-]{1,100}")
_RECEIPT = re.compile(r"[A-Za-z0-9_-]{1,96}")
_FORM_SCRIPT = """form => ({
    action: form.action,
    method: form.method,
    encoding: form.enctype,
    job: form.dataset.jobId,
    unsupported: form.hasAttribute("onsubmit") || form.noValidate ||
                 (form.target && form.target !== "_self"),
    fields: Array.from(form.elements).filter(
      el => ["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName) &&
        !el.matches(":disabled") && !["submit", "reset", "button"].includes(el.type)
    ).map(el => ({
        name: el.name,
        label: Array.from(el.labels || []).map(label => label.textContent.trim()).join(" ").slice(0, 240),
        kind: el.type,
        required: el.required,
        initial_value: el.value,
        constraints: ["pattern", "maxlength", "minlength", "min", "max", "step",
                      "accept", "multiple", "readonly"].map(attr => el.getAttribute(attr)),
        external: !form.contains(el),
    })),
})"""
_BUTTON_SCRIPT = """el => !el.disabled && !["name", "formaction", "formmethod", "formenctype",
    "formtarget", "formnovalidate", "onclick"].some(attr => el.hasAttribute(attr))"""


def _normalize(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _exact_payload(route: Route, preview: Preview, content: bytes | None) -> bool:
    body = route.request.post_data_buffer
    content_type = route.request.headers.get("content-type", "")
    if (
        not body
        or len(body) > 10_100_000
        or not re.fullmatch(
            r"multipart/form-data; boundary=[A-Za-z0-9'()+_,./:=?\-]{1,80}",
            content_type,
        )
    ):
        return False
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: "
        + content_type.encode("ascii")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + body
    )
    fields = {item.field: _normalize(item.value) for item in preview.answers}
    files = (
        {preview.upload_field: (preview.resume.filename, content, "application/pdf")}
        if preview.resume and preview.upload_field
        else {}
    )
    assert preview.form is not None
    empty = {
        item.name for item in preview.form.controls if item.kind == "file"
    } - files.keys()
    observed: set[str] = set()
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if (
            part.get_content_disposition() != "form-data"
            or name in observed
            or part.defects
        ):
            return False
        observed.add(name)
        filename = part.get_filename()
        payload = part.get_payload(decode=True)
        if name in fields and filename is None:
            try:
                if _normalize(payload.decode("utf-8")) != fields[name]:
                    return False
            except (AttributeError, UnicodeDecodeError):
                return False
        elif name in files:
            if (filename, payload, part.get_content_type()) != files[name]:
                return False
        elif name not in empty or filename != "" or payload != b"":
            return False
    return not message.defects and observed == fields.keys() | files.keys() | empty


class FixtureBrowser:
    def __init__(self, page: Page, target: Target) -> None:
        self.page = page
        self.target = target
        self.form = page.locator(ADAPTERS[target.provider].selector)
        self.armed: tuple[Preview, bytes | None] | None = None
        self.forwarded = False
        self.post_status: int | None = None

    def route(self, route: Route) -> None:
        request = route.request
        is_page = (
            request.is_navigation_request() and request.resource_type == "document"
        )
        is_form = (
            is_page and request.url == self.target.form_url and request.method == "GET"
        )
        is_submit = (
            is_page
            and request.url == self.target.submit_url
            and request.method == "POST"
            and self.armed is not None
            and not self.forwarded
            and _exact_payload(route, *self.armed)
        )
        if not is_form and not is_submit:
            route.abort()
            return
        if is_submit:
            # Consume the in-memory gate before any bytes leave the browser executor.
            self.forwarded = True
        try:
            response = route.fetch(max_redirects=0, max_retries=0, timeout=3500)
            if is_submit:
                self.post_status = response.status
            if 300 <= response.status < 400:
                route.abort()
            else:
                route.fulfill(response=response)
        except PlaywrightError:
            route.abort()

    def inspect(self) -> Form:
        try:
            response = self.page.goto(
                self.target.form_url, wait_until="domcontentloaded"
            )
        except PlaywrightError:
            raise ApplicationError(
                "portal_unavailable", "The permitted form could not be opened."
            ) from None
        if (
            response is None
            or not response.ok
            or self.page.url != self.target.form_url
            or self.page.locator(_CHALLENGE).count()
            or self.page.get_by_text(
                re.compile(
                    r"verify (that )?you are human|security check|\bCAPTCHA\b", re.I
                )
            ).count()
        ):
            raise ApplicationError(
                "interaction_required",
                "The portal requires manual review or interaction.",
            )
        if self.form.count() != 1:
            raise ApplicationError(
                "unsupported_form",
                "The expected application form could not be identified.",
            )
        if len(self.page.frames) != 1:
            raise ApplicationError(
                "interaction_required",
                "The form uses a separate frame that requires manual review.",
            )
        specification = self.form.evaluate(_FORM_SCRIPT)
        raw_fields = specification.pop("fields")
        if (
            specification["action"] != self.target.submit_url
            or specification["method"] != "post"
            or specification["encoding"] != "multipart/form-data"
            or specification["job"] != str(self.target.opportunity_id)
            or specification["unsupported"]
            or not 0 < len(raw_fields) <= 40
        ):
            raise ApplicationError(
                "unsupported_form",
                "The form does not match the permitted posting and submit route.",
            )
        names = set()
        controls = []
        for raw in raw_fields:
            name = raw["name"]
            if (
                not _FIELD.fullmatch(name)
                or name in names
                or raw.pop("external")
                or len(raw["initial_value"]) > 2000
                or any(item and len(item) > 240 for item in raw["constraints"])
            ):
                raise ApplicationError(
                    "unsupported_form",
                    "The form has ambiguous or unsupported controls.",
                )
            names.add(name)
            controls.append(Control.model_validate(raw))
        button = self.form.locator(_SUBMIT)
        if button.count() != 1 or not button.evaluate(_BUTTON_SCRIPT):
            raise ApplicationError(
                "interaction_required", "The submit control requires manual review."
            )
        return Form(
            url=self.page.url, action=specification["action"], controls=tuple(controls)
        )

    def fill(self, preview: Preview, content: bytes | None) -> None:
        """Send no network writes while checking values against native form constraints."""
        for item in preview.answers:
            control = self.form.locator(f'[name="{item.field}"]')
            if item.origin == "form" and control.get_attribute("type") == "hidden":
                continue
            control.fill(item.value)
            if _normalize(control.input_value()) != _normalize(item.value):
                raise ApplicationError(
                    "validation_failed",
                    f"The form changed the value of {item.label or item.field}.",
                )
        if preview.resume and preview.upload_field:
            self.form.locator(f'[name="{preview.upload_field}"]').set_input_files(
                {
                    "name": preview.resume.filename,
                    "mimeType": "application/pdf",
                    "buffer": content,
                }
            )
        invalid = self.form.evaluate(
            "form => Array.from(form.elements).filter(el => el.willValidate && !el.validity.valid).map(el => el.name)"
        )
        if invalid:
            raise ApplicationError(
                "validation_failed",
                "The form rejected one or more fields: " + ", ".join(invalid),
            )

    def submit(self, preview: Preview, content: bytes | None) -> str | None:
        self.armed = (preview, content)
        self.form.locator(_SUBMIT).click()
        self.page.wait_for_url(self.target.submit_url, wait_until="domcontentloaded")
        result = self.page.locator("[data-application-confirmation]")
        if (
            self.forwarded
            and self.post_status is not None
            and 200 <= self.post_status < 300
            and result.count() == 1
            and result.is_visible()
            and result.get_attribute("data-job-id") == str(self.target.opportunity_id)
        ):
            receipt = result.get_attribute("data-receipt") or ""
            if _RECEIPT.fullmatch(receipt):
                return receipt
        return None


@contextmanager
def browser_for(target: Target) -> Iterator[FixtureBrowser]:
    # This boundary stays closed to real portals until a separately verified integration is added.
    if target.mode != "fixture" or not all(
        url
        and re.fullmatch(
            r"http://127\.0\.0\.1:[0-9]{4,5}/[a-z]+/[a-f0-9-]+/(?:apply|submit)", url
        )
        for url in (target.form_url, target.submit_url)
    ):
        raise ApplicationError(
            "permission_required",
            "Browser execution is limited to the local fixture portal.",
        )
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                chromium_sandbox=True,
                timeout=7000,
                args=["--disable-background-networking"],
            )
            context = browser.new_context(
                service_workers="block",
                accept_downloads=False,
                java_script_enabled=False,
            )
            try:
                context.set_default_timeout(3800)
                context.route_web_socket("**/*", lambda socket: socket.close())
                page = context.new_page()
                executor = FixtureBrowser(page, target)
                context.route("**/*", executor.route)
                yield executor
            finally:
                context.close()
                browser.close()
    except PlaywrightError:
        raise ApplicationError(
            "browser_error",
            "The isolated browser could not complete the form operation.",
        ) from None
