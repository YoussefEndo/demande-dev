import json
import re
from pathlib import Path

from flask import Blueprint, abort, has_request_context, redirect, request, session, url_for
from markupsafe import Markup, escape

DEFAULT_LANGUAGE = "fr"
LANGUAGES = {"fr": "Français", "en": "English"}
LANGUAGE_SWITCH_LABELS = {"fr": "Passer en anglais", "en": "Switch to French"}

_CATALOG_PATH = Path(__file__).with_name("translations") / "en.json"
with _CATALOG_PATH.open(encoding="utf-8") as _catalog_file:
    _ENGLISH = json.load(_catalog_file)

_DYNAMIC_ENGLISH = []
for _source, _target in _ENGLISH.items():
    _placeholders = list(re.finditer(r"\{([A-Za-z_]\w*)\}", _source))
    if not _placeholders:
        continue
    _parts = []
    _names = []
    _offset = 0
    for _match in _placeholders:
        _parts.append(re.escape(_source[_offset : _match.start()]))
        _parts.append(r"([\s\S]*?)")
        _names.append(_match.group(1))
        _offset = _match.end()
    _parts.append(re.escape(_source[_offset:]))
    _DYNAMIC_ENGLISH.append(
        (re.compile("^" + "".join(_parts) + "$"), _names, _target)
    )
_DYNAMIC_ENGLISH.sort(key=lambda item: len(item[2]), reverse=True)

i18n = Blueprint("i18n", __name__)


def get_language():
    if not has_request_context():
        return DEFAULT_LANGUAGE
    language = str(session.get("lang") or DEFAULT_LANGUAGE).lower()
    return language if language in LANGUAGES else DEFAULT_LANGUAGE


def _translation_for(text):
    if text in _ENGLISH:
        return _ENGLISH[text], {}
    for pattern, names, translated in _DYNAMIC_ENGLISH:
        match = pattern.fullmatch(text)
        if match:
            values = {}
            for name, value in zip(names, match.groups()):
                values.setdefault(name, escape(value))
            return translated, values
    return text, None


def translate(text, **kwargs):
    if get_language() == "en":
        text, dynamic_values = _translation_for(text)
        if dynamic_values:
            kwargs = {**dynamic_values, **kwargs}
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            pass
    return text


def tr(message, **kwargs):
    safe_values = {key: escape(value) for key, value in kwargs.items()}
    translated = translate(message, **safe_values)
    if get_language() == "en":
        # A catalog hit is a trusted template; captured dynamic values are
        # escaped by _translation_for().
        if message in _ENGLISH or _translation_for(message)[1] is not None:
            return Markup(translated)
    elif message in _ENGLISH:
        return Markup(translated)
    if kwargs:
        # All call sites with named placeholders use literal templates from
        # the application code. Their values are escaped above.
        return Markup(translated)
    # Unknown strings may come from forms or other user input. Let Jinja
    # autoescaping handle them instead of marking them as safe HTML.
    return escape(translated)


def count_label(count, singular, plural=None):
    word = translate(singular if count == 1 else (plural or f"{singular}s"))
    return f"{count} {word}"


def plural_label(count, singular, plural=None):
    return translate(singular if count == 1 else (plural or f"{singular}s"))


def format_datetime(value):
    suffix = " at " if get_language() == "en" else " à "
    return f"{value.strftime('%d/%m/%Y')}{suffix}{value.strftime('%H:%M')}"


def count_label_compat(count, legacy_fr, singular, plural=None):
    if get_language() == "fr":
        return f"{count} {legacy_fr}"
    return count_label(count, singular, plural)


def plural_label_compat(count, legacy_fr, singular, plural=None):
    if get_language() == "fr":
        return legacy_fr
    return plural_label(count, singular, plural)


def clear_session_keep_language():
    language = session.get("lang")
    session.clear()
    if language in LANGUAGES:
        session["lang"] = language


def _safe_next_url(target):
    if (
        not target
        or not target.startswith("/")
        or target.startswith("//")
        or "\\" in target
    ):
        return None
    return target


@i18n.route("/langue/<lang>")
def changer_langue(lang):
    if lang not in LANGUAGES:
        abort(404)
    session["lang"] = lang
    return redirect(_safe_next_url(request.args.get("next")) or url_for("main.index"))


def init_i18n(app):
    app.register_blueprint(i18n)
    app.jinja_env.globals["t"] = tr
    app.jinja_env.globals["tr"] = tr
    app.jinja_env.globals["count_label"] = count_label
    app.jinja_env.globals["plural_label"] = plural_label
    app.jinja_env.globals["format_datetime"] = format_datetime
    app.jinja_env.globals["count_label_compat"] = count_label_compat
    app.jinja_env.globals["plural_label_compat"] = plural_label_compat

    @app.context_processor
    def injecter_contexte_i18n():
        language = get_language()
        other_language = "en" if language == "fr" else "fr"
        return {
            "current_language": language,
            "other_language": other_language,
            "language_name": LANGUAGES[language],
            "other_language_name": LANGUAGES[other_language],
            "language_switch_label": LANGUAGE_SWITCH_LABELS[language],
        }
