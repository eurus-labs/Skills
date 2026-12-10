# Placeholders

This repository carries no real organization, repository or product name. Each one is written as a
placeholder, `{{NAME}}`, and `tools/fill_placeholders.py` replaces it with the value you put in one TOML
file. Start from `config.example.toml`.

| Placeholder | Meaning | Example |
| --- | --- | --- |
| `{{ORG_NAME}}` | The organization that owns the marketplace. Lowercase words joined by `-`. | `acme-corp` |
| `{{MARKETPLACE_NAME}}` | The marketplace name: the part after `@` in `plugin install <plugin>@<marketplace>`. Lowercase words joined by `-`. | `acme-skills` |
| `{{AUTHOR_NAME}}` | The plugin author shown in each `plugin.json`. | `Acme Skills Team` |
| `{{PRODUCT_NAME}}` | The product name on the web page. | `Acme Skills` |
| `{{REPO_SLUG}}` | The repository as `owner/name`, used in `marketplace add` and in the catalog. | `acme-corp/skills` |
| `{{REPO_URL}}` | The `https` URL of the repository, with no trailing `/`. | `https://github.com/acme-corp/skills` |
| `{{PAGES_URL}}` | The `https` URL of the published web page. | `https://acme-corp.github.io/skills/` |
| `{{CATALOG_URL}}` | The `https` URL of the raw `catalog.json` the page reads. | `https://raw.githubusercontent.com/acme-corp/skills/main/catalog.json` |

## Run it

```bash
# a filled copy; this checkout keeps its placeholders, so you can run it again with another config
python3 tools/fill_placeholders.py my-config.toml --out ../my-skills --verify

# or fill this checkout in place (`git checkout .` brings the placeholders back)
python3 tools/fill_placeholders.py my-config.toml --in-place --verify

# list placeholders still unfilled
python3 tools/fill_placeholders.py --check
```

The script refuses a config with a missing or unknown key, or a value that breaks its rule (for example a
marketplace name with capital letters). It never replaces anything in this page, the script, its test or
`config.example.toml`. `--verify` then runs `tools/validate.py`, `tools/materialize.py --check` and
`tools/build_catalog.py --check` on the result.

The files in this checkout, with placeholders still in them, are a template: `tools/validate.py` and the tests
need real values, so run them on the filled copy.

## Add a new placeholder

1. Add the key, its rule and its meaning to `KEYS` in `tools/fill_placeholders.py`.
2. Use `{{NEW_KEY}}` where the value belongs, and add the key to `config.example.toml` and to the table above.
