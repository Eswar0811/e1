Import("env")

from pathlib import Path

# "Heltec ESP32 Dev-Boards" bundles TinyGPS++'s implementation in its src/
# root but never ships the HT_TinyGPS++.h header it #includes -- with
# lib_ldf_mode = deep+ (platformio.ini, needed so the radio driver .c files
# that nothing #includes still get compiled) forcing every .c/.cpp under a
# pulled-in library's src/ to compile, that missing header fails the whole
# build even though this project has no GPS feature and never calls into it.
# lib_deps points at the git repo unpinned (or a re-fetched cache can predate
# a version pin added later), so this file's name keeps changing upstream
# (seen so far: j.cpp, asd.cpp, f.cpp) -- match by content instead of name so
# a future rename doesn't silently break this again.
# Renaming it out of the way is idempotent (skips once already renamed) and
# safe to re-run on every build, including after a fresh lib re-fetch.
src_dir = (
    Path(env.subst("$PROJECT_LIBDEPS_DIR"))
    / env.subst("$PIOENV")
    / "Heltec ESP32 Dev-Boards"
    / "src"
)
if src_dir.is_dir():
    for stub in src_dir.glob("*.cpp"):
        try:
            if "HT_TinyGPS" in stub.read_text(errors="ignore"):
                stub.rename(stub.with_suffix(".cpp.disabled"))
        except OSError:
            pass
