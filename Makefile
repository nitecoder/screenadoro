# The installer runs as root. Ship only the reviewed files from a single commit.
DIST_FILES := README.md install.sh screenpeekd.service screenpeek-capture \
              screenpeek.py screenpeekd.py settings.py web_ui.py timeline.js

.PHONY: dist
dist:
	@set -eu; \
	commit=$$(git rev-parse --verify HEAD); \
	name=screenpeek-$$(git rev-parse --short=12 "$$commit"); \
	git diff --quiet "$$commit" -- $(DIST_FILES) || { \
	    echo "Commit changes to the distribution files before packaging." >&2; exit 1; \
	}; \
	mkdir -p dist; \
	tmp=$$(mktemp dist/.screenpeek.XXXXXXXX); \
	trap 'rm -f "$$tmp"' EXIT; \
	git archive --format=tar.gz --prefix="$$name/" -o "$$tmp" "$$commit" -- $(DIST_FILES); \
	tar -tzf "$$tmp" >/dev/null; \
	mv "$$tmp" "dist/$$name.tar.gz"; \
	echo "Created dist/$$name.tar.gz"

clean:
	[ -d dist ] && rm dist/*
