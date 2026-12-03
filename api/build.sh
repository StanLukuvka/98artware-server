#!/bin/sh
# Copies the art98 client code from the deployed repo, then builds the API image.
set -e
cd "$(dirname "$0")"
rm -rf src && mkdir src
cp -r ~/art98/repo/core/art98 src/art98
cp -r ~/art98/repo/recipes/helpers src/helpers
cp -r ~/art98/repo/guest/build src/guest-build
mkdir -p ../data && sudo chown 1001:1001 ../data # the API's job folder
sudo docker build -t localhost/artware-api:latest .
