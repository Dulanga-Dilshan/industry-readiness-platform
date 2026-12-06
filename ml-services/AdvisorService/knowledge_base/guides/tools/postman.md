---
id: tool-postman
title: Postman
type: tool
cluster: Software Engineering
status: approved
last_reviewed: '2026-12-06'
---
# Postman

## What it is
Postman sends HTTP requests and lets you inspect the response status, headers, and body. You can reuse requests by saving them to a collection. [Postman request guide](https://learning.postman.com/docs/use/send-requests/create-requests/request-basics/)

## How to start
Create a request with a method and URL, then add headers and a body as required by the API. For a local AdvisorService smoke test, send a GET to `/advisor/health` and inspect the JSON. Keep credentials and private data out of shared collections.
