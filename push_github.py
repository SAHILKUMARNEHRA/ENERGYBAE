#!/usr/bin/env python3
"""Push project to GitHub - run this script directly."""
import subprocess
import os

os.chdir("/Users/sahilkumar/Downloads/anti/solar-bill-automation")

cmds = [
    ["git", "init"],
    ["git", "add", "-A"],
    ["git", "commit", "-m", "Add solar bill extraction with AI pipeline and Google Sheets sync"],
    ["git", "branch", "-M", "main"],
]

for cmd in cmds:
    print(f"Running: {' '.join(cmd)}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(r.stdout.strip())
    if r.stderr.strip():
        print(r.stderr.strip())

# Set remote
subprocess.run(["git", "remote", "remove", "origin"], capture_output=True)
subprocess.run(["git", "remote", "add", "origin", "https://github.com/SAHILKUMARNEHRA/ENERGYBAE.git"], capture_output=True)

print("Pushing to GitHub...")
r = subprocess.run(["git", "push", "-u", "origin", "main", "--force"], capture_output=True, text=True)
print(r.stdout.strip())
if r.stderr.strip():
    print(r.stderr.strip())
print("DONE!")
