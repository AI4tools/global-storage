#!/bin/bash
# projdb 构建脚本（MinGW g++ 13）
set -e
cd "$(dirname "$0")"
mkdir -p build data

SQLITE_FLAGS="-O2 -std=c11 -w -DSQLITE_ENABLE_FTS5 -DSQLITE_ENABLE_RTREE -DSQLITE_THREADSAFE=1 \
-DSQLITE_DEFAULT_WAL_SYNCHRONOUS=1 -DSQLITE_OMIT_DEPRECATED"

if [ ! -f build/sqlite3.o ] || [ vendor/sqlite3.c -nt build/sqlite3.o ]; then
  echo "[1/3] compiling sqlite3.c amalgamation ..."
  gcc $SQLITE_FLAGS -c vendor/sqlite3.c -o build/sqlite3.o
else
  echo "[1/3] sqlite3.o up to date"
fi

echo "[2/3] compiling projdb ..."
g++ -std=c++20 -O2 -Wall -Wextra -Wno-unused-parameter -Wno-missing-field-initializers \
    -Isrc -Ivendor \
    src/common.cpp src/json.cpp src/textproc.cpp src/scanner.cpp src/db.cpp src/ai.cpp \
    src/cmd_ai.cpp src/mcp.cpp src/main.cpp \
    build/sqlite3.o -o build/projdb.exe \
    -static -static-libgcc -static-libstdc++ -lpthread

echo "[3/3] ok -> $(ls -lh build/projdb.exe | awk '{print $5}') build/projdb.exe"
