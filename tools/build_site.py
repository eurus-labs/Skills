#!/usr/bin/env python3
"""Assemble the public catalog page: the files under site/, catalog.json and three extension modules, in one folder.

    python3 tools/build_site.py --out /tmp/site          # write the page into a new or empty folder
    python3 tools/build_site.py --out /tmp/site --force  # overwrite these files in a folder that is not empty
    python3 -m http.server -d /tmp/site                  # preview it at http://localhost:8000/

The page (site/) reads `./catalog.json` next to it, and runs the extension's own `theme.js`, `commands.js` and
`catalog.js` from `vendor/`, so its install commands and score rules are the extension's. The GitHub Pages workflow
(.github/workflows/pages.yml) runs this same command. Exactly these files are written, and nothing else is copied,
so no test, no `.vsix` and no dotfile can reach the published site:

    index.html  site.css  model.js  app.js  catalog.json
    vendor/theme.js  vendor/commands.js  vendor/catalog.js

It refuses to write into a folder that already holds something, unless `--force` is given. Every source is checked
before the first byte is written, so a failure leaves the folder as it was.

Standard library only. No network call. Writes only under --out.
"""

import argparse
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (published path, source path relative to the repository), in the order they are written.
FILES = (
    ("index.html", "site/index.html"),
    ("site.css", "site/site.css"),
    ("model.js", "site/model.js"),
    ("app.js", "site/app.js"),
    ("catalog.json", "catalog.json"),
    ("vendor/theme.js", "extensions/vscode/src/theme.js"),
    ("vendor/commands.js", "extensions/vscode/src/commands.js"),
    ("vendor/catalog.js", "extensions/vscode/src/catalog.js"),
)


def published_paths():
    return [name for name, _ in FILES]


def main(argv=None, repo=REPO):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, help="the folder to write the site into")
    parser.add_argument("--force", action="store_true",
                        help="write into a folder that is not empty, replacing these files")
    args = parser.parse_args(argv)

    sources = []
    for name, relative in FILES:
        source = os.path.join(repo, *relative.split("/"))
        if not os.path.isfile(source):
            print("build_site: missing %s" % relative, file=sys.stderr)
            return 1
        sources.append((name, source))

    out = os.path.abspath(args.out)
    if os.path.exists(out):
        if not os.path.isdir(out):
            print("build_site: %s is not a folder" % args.out, file=sys.stderr)
            return 1
        if os.listdir(out) and not args.force:
            print("build_site: %s is not empty; nothing was written. Use --force to replace the site files in it."
                  % args.out, file=sys.stderr)
            return 1

    for name, source in sources:
        target = os.path.join(out, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(source, target)
    print("wrote %d files to %s" % (len(sources), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
