#!/usr/bin/env bash

aws cloudfront create-invalidation --distribution-id=E2YB8981MIX7N6 --paths /index.html
aws cloudfront create-invalidation --distribution-id=E2YB8981MIX7N6 --paths /js/*.js
