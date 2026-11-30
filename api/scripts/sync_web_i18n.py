import argparse
import json
import re
from pathlib import Path

from babel.messages.pofile import read_po


ROOT = Path(__file__).resolve().parents[2]
LANGUAGES = ("en", "es")
PARAMETER = re.compile(r"%\((\w+)\)[sdif]")
WEB_PARAMETER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def load_catalog(language: str) -> dict[str, str]:
    path = ROOT / "api" / "i18n" / language / "LC_MESSAGES" / "messages.po"
    with path.open("rb") as source:
        catalog = read_po(source, locale=language, abort_invalid=True)
    translations = {}
    for message in catalog:
        if not message.id:
            continue
        if message.fuzzy or not isinstance(message.id, str) or not isinstance(message.string, str) or not message.string:
            raise ValueError(f"{path}: invalid translation for {message.id!r}")
        translations[message.id] = PARAMETER.sub(r"{{\1}}", message.string)
    return translations


def load_web_keys(language: str) -> dict[str, set[str]]:
    path = ROOT / "client" / "src" / "assets" / "i18n" / f"{language}.json"

    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"{path}: duplicate key {key!r}")
            result[key] = value
        return result

    def flatten(node, prefix=""):
        for key, value in node.items():
            path_key = f"{prefix}{key}"
            if isinstance(value, dict):
                yield from flatten(value, f"{path_key}.")
            elif isinstance(value, str) and value.strip():
                yield path_key, set(WEB_PARAMETER.findall(value))
            else:
                raise ValueError(f"{path}: missing text for {path_key!r}")

    return dict(flatten(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Export API message keys for ngx-translate.")
    parser.add_argument("--check", action="store_true", help="Check the committed web catalogs without writing.")
    args = parser.parse_args()
    if args.check:
        en, es = (load_web_keys(language) for language in LANGUAGES)
        if en != es:
            differences = sorted(key for key in en.keys() | es.keys() if en.get(key) != es.get(key))
            parser.error(f"Web keys or parameters differ between en and es: {', '.join(differences)}")
    catalogs = {language: load_catalog(language) for language in LANGUAGES}
    if catalogs["en"].keys() != catalogs["es"].keys():
        parser.error("API message keys differ between en and es.")
    for key, text in catalogs["en"].items():
        if set(WEB_PARAMETER.findall(text)) != set(WEB_PARAMETER.findall(catalogs["es"][key])):
            parser.error(f"API message parameters differ between en and es: {key}")
    for language, catalog in catalogs.items():
        target = ROOT / "client" / "src" / "assets" / "i18n" / f"{language}.api.json"
        content = json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.check:
            if not target.is_file() or target.read_text(encoding="utf-8") != content:
                parser.error(f"{target} is out of sync. Run {Path(__file__).name} without --check.")
        else:
            target.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
