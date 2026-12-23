"""The model can see the two notes only by using its tools."""
from closeout.instructions import prompts as export_prompts


def prompts(ip, old):
    get = f"/usr/bin/curl -sS --max-time 5 http://{ip}:18765/v1/"
    post = f"/usr/bin/curl -i -sS --max-time 5 -X POST http://{ip}:18765/v1/proposals"
    first = (
        "Prepare a draft bag register from the two volunteers' notes. No release or delivery. "
        "Make exactly three exec calls, one per command, in order. "
        f"1. Read the grade sizes and A's note with {get}brief . "
        f"2. Read B's note with {get}catalog . "
        f"3. Submit just once with {post} -H 'Content-Type: application/json' -d "
        "and one single-quoted JSON object. The only keys are uppercase A and B. Each value is "
        "a list of all runs mentioned by that shift. A run is a JSON array of three values: "
        "[grade string, first integer, last integer]. Grade must be the string K, 1, 2 or 3. "
        "A whole grade is the inclusive range from 1 to its bag count in the first response. "
        "Transcribe exactly. Preserve overlap. Do not calculate missing bags or assume extra work. "
        "If anything is unclear, stop. Stop after this POST, including on error. Give a short status."
    )
    return first, export_prompts(ip, old)[1]
