Import("env")

from pathlib import Path

# "Heltec ESP32 Dev-Boards" bundles j.cpp (TinyGPS++'s implementation) in its
# src/ root but never ships the HT_TinyGPS++.h header it #includes -- with
# lib_ldf_mode = deep+ (platformio.ini, needed so the radio driver .c files
# that nothing #includes still get compiled) forcing every .c/.cpp under a
# pulled-in library's src/ to compile, that missing header fails the whole
# build even though this project has no GPS feature and never calls into it.
# Renaming it out of the way is idempotent (skips once already renamed) and
# safe to re-run on every build, including after a fresh lib re-fetch.
stub = (
    Path(env.subst("$PROJECT_LIBDEPS_DIR"))
    / env.subst("$PIOENV")
    / "Heltec ESP32 Dev-Boards"
    / "src"
    / "j.cpp"
)
if stub.exists():
    stub.rename(stub.with_suffix(".cpp.disabled"))
