#!/usr/bin/env python3
# bounty-broker/gh.py — GitHub API helper functions

import requests


def get_json(url, headers, params=None):
    resp = requests.get(url, headers=headers, params=params)
    resp.raise_for_status()
    return resp.json()


def post_json(url, headers, json_data=None):
    resp = requests.post(url, headers=headers, json=json_data)
    resp.raise_for_status()
    return resp.json()


def patch_json(url, headers, json_data=None):
    resp = requests.patch(url, headers=headers, json=json_data)
    resp.raise_for_status()
    return resp.json()


def delete_json(url, headers):
    resp = requests.delete(url, headers=headers)
    resp.raise_for_status()
    return resp.status_code
