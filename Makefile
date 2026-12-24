# The installer runs as root. Ship only the reviewed files from a single commit.
DIST_FILES := README.md install.sh firewall.py screenadorod.service screenadoro-capture \
              screenadoro.py screenadorod.py settings.py web/login.html web/viewer.html \
              web/style.css web/login.js web/viewer.js web/history.js web/timeline.js

.PHONY: dist clean
dist:
	@set -eu; \
	commit=$$(git rev-parse --verify HEAD); \
	name=screenadoro-$$(git rev-parse --short=12 "$$commit"); \
	git diff --quiet "$$commit" -- $(DIST_FILES) || { \
	    echo "Commit changes to the distribution files before packaging." >&2; exit 1; \
	}; \
	mkdir -p dist; \
	tmp=$$(mktemp dist/.screenadoro.XXXXXXXX); \
	trap 'rm -f "$$tmp"' EXIT; \
	git archive --format=tar.gz --prefix="$$name/" -o "$$tmp" "$$commit" -- $(DIST_FILES); \
	tar -tzf "$$tmp" >/dev/null; \
	mv "$$tmp" "dist/$$name.tar.gz"; \
	echo "Created dist/$$name.tar.gz"

clean:
	rm -f dist/screenadoro-*.tar.gz
