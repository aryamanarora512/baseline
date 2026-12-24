#!/bin/bash
# Builds Baseline.app for Apple silicon Macs, with its server inside, and packs it into a DMG.
#
#   mac/build-dmg.sh
#
# Needs Xcode and the backend's virtual environment (backend/.venv). The first run downloads a
# redistributable Python (23 MB) and checks its hash. Everything it makes is in mac/build/.
#
# Signing: with no paid Apple developer identity the app is signed "ad hoc", so macOS asks the
# person to allow it the first time (README, "Install on a Mac"). With one, set
#   SIGN_IDENTITY="Developer ID Application: …" NOTARY_PROFILE=<notarytool profile>
# and the same script signs it properly and has Apple notarise it.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
BUILD=$ROOT/mac/build
PYTHON_RELEASE=20261215
PYTHON_FILE=cpython-3.13.18+$PYTHON_RELEASE-aarch64-apple-darwin-install_only_stripped.tar.gz
PYTHON_SHA=d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8
IDENTITY=${SIGN_IDENTITY:--}
DMG=$BUILD/Baseline-mac-apple-silicon.dmg

say() { printf '\n== %s\n' "$1"; }

say "Python runtime"
mkdir -p "$BUILD/runtime"
if [ ! -f "$BUILD/runtime/$PYTHON_FILE" ]; then
  curl -fsSL -o "$BUILD/runtime/$PYTHON_FILE" \
    "https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_RELEASE/${PYTHON_FILE/+/%2B}"
fi
echo "$PYTHON_SHA  $BUILD/runtime/$PYTHON_FILE" | shasum -a 256 -c -

say "App"
xcodebuild build -quiet -project ios/Baseline.xcodeproj -scheme Baseline -configuration Release \
  -destination 'generic/platform=macOS,variant=Mac Catalyst' -derivedDataPath "$BUILD/dd" \
  ARCHS=arm64 ONLY_ACTIVE_ARCH=NO CODE_SIGNING_ALLOWED=NO 2>&1 | grep -vE 'MetalToolchain|AppIntents|^$' || true
STAGE=$BUILD/stage
rm -rf "$STAGE" && mkdir -p "$STAGE"
ditto "$BUILD/dd/Build/Products/Release-maccatalyst/Baseline.app" "$STAGE/Baseline.app"
strip -rSTx "$STAGE/Baseline.app/Contents/MacOS/Baseline" 2>/dev/null  # debug symbols, which name folders on this Mac
RESOURCES=$STAGE/Baseline.app/Contents/Resources
SERVER=$RESOURCES/server
mkdir -p "$SERVER/app" "$SERVER/packages" "$RESOURCES/Licenses"

say "Server"
tar xzf "$BUILD/runtime/$PYTHON_FILE" -C "$SERVER"
cp "$SERVER/python/lib/python3.13/LICENSE.txt" "$RESOURCES/Licenses/Python.txt"
mv "$SERVER/python/bin/python3.13" "$SERVER/python/bin/baseline-server"  # the name Activity Monitor shows
find "$SERVER/python/bin" -mindepth 1 ! -name baseline-server -delete
# Not used by a server: Tk, IDLE, headers, pip, Python's own tests.
(cd "$SERVER/python" && rm -rf include share lib/pkgconfig lib/tcl9* lib/tk9* lib/itcl* lib/thread* lib/libtcl* lib/*.tbd* \
  && cd lib/python3.13 && rm -rf site-packages/* idlelib tkinter turtledemo turtle.py ensurepip test lib2to3 pydoc_data config-3.13-darwin \
  && rm -f lib-dynload/_tkinter* lib-dynload/_test* lib-dynload/xxlimited*)

# Named packages only. Garmin's SDK stays out: its licence doesn't allow passing it on
# (training/fit_format.py is used instead). PostgreSQL and gunicorn are for the deployed API.
SITE=$(echo backend/.venv/lib/python3.*/site-packages)
for package in django rest_framework knox asgiref sqlparse dj_database_url dotenv whitenoise tzdata; do
  rsync -a --exclude __pycache__ --exclude tests "$SITE/$package" "$SERVER/packages/"
done
cp "$SITE/typing_extensions.py" "$SERVER/packages/"
find "$SERVER/packages/django" -type d -path '*/locale/*' -prune ! -name en ! -name en_US -exec rm -rf {} +
find "$SERVER/packages/rest_framework" -type d -path '*/locale/*' -prune ! -name en ! -name en_US -exec rm -rf {} +
rm -rf "$SERVER/packages/django/contrib/admin/static" "$SERVER/packages/django/contrib/gis" "$SERVER/packages/rest_framework/static"
for info in "$SITE"/{django,djangorestframework,django_rest_knox,asgiref,sqlparse,dj_database_url,python_dotenv,whitenoise,tzdata,typing_extensions}-*.dist-info; do
  name=$(basename "$info" | sed 's/-[0-9].*//')
  find "$info" -type f \( -iname 'licen*' -o -iname 'notice*' -o -iname 'copying*' \) -exec cat {} + > "$RESOURCES/Licenses/$name.txt"
  [ -s "$RESOURCES/Licenses/$name.txt" ] || { echo "no licence text found for $name" >&2; exit 1; }
done
cp ios/Baseline/Design/Fonts/Inter-OFL.txt "$RESOURCES/Licenses/Inter font.txt"

# Baseline's own code, by folder. Never the backend's root, where databases and keys live.
for part in accounts training coach config desktop; do
  rsync -a --exclude __pycache__ --exclude tests --exclude tests.py --exclude evals --exclude documents \
    --exclude 'dev_token.py' --exclude '*_eval.py' --exclude 'coach_sft_export.py' "backend/$part" "$SERVER/app/"
done
cp mac/run.py "$SERVER/run.py"
mkdir "$SERVER/app/staticfiles"  # the reset page needs none; this only keeps the log quiet
# Compiled ahead, because the app never writes inside itself. The paths recorded are the app's, not this Mac's.
"$SERVER/python/bin/baseline-server" -I -B -m compileall -q -f -j 0 --invalidation-mode unchecked-hash \
  -s "$SERVER" -p server "$SERVER/python/lib" "$SERVER/packages" "$SERVER/app"

say "Nothing private inside"
found=$(find "$STAGE" -iname '*.sqlite3*' -o -iname '*.fit' -o -iname '.env*' -o -iname '*secret*key' -o -ipath '*garmin_fit_sdk*' | head)
leaks=$(grep -raliE "/Users/$USER|$(git config user.email)" "$STAGE" | head || true)
if [ -n "$found$leaks" ]; then printf 'refusing to pack:\n%s\n%s\n' "$found" "$leaks" >&2; exit 1; fi
echo "ok"

say "Sign (${IDENTITY/#-/ad hoc})"
RUNTIME=(); [ "$IDENTITY" = "-" ] || RUNTIME=(--options runtime --timestamp --entitlements mac/server.entitlements)
find "$SERVER" -type f \( -name '*.so' -o -name '*.dylib' -o -name baseline-server \) -print0 \
  | xargs -0 codesign --force --sign "$IDENTITY" ${RUNTIME[@]+"${RUNTIME[@]}"} 2>/dev/null
RUNTIME=(); [ "$IDENTITY" = "-" ] || RUNTIME=(--options runtime --timestamp --entitlements mac/app.entitlements)
codesign --force --sign "$IDENTITY" ${RUNTIME[@]+"${RUNTIME[@]}"} "$STAGE/Baseline.app"
codesign --verify --deep --strict "$STAGE/Baseline.app" && echo "signature holds"

say "DMG"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname Baseline -srcfolder "$STAGE" -fs HFS+ -format ULMO "$DMG"
if [ "$IDENTITY" != "-" ]; then
  codesign --sign "$IDENTITY" --timestamp "$DMG"
  [ -z "${NOTARY_PROFILE:-}" ] || { xcrun notarytool submit "$DMG" --keychain-profile "$NOTARY_PROFILE" --wait && xcrun stapler staple "$DMG"; }
fi
du -sh "$STAGE/Baseline.app" "$DMG"
shasum -a 256 "$DMG"
