from groq import Groq
import os

# ─────────────────────────────────────────────────────────
# PASTE YOUR GROQ API KEY HERE
# Get it free from: console.groq.com (no credit card needed)
# ─────────────────────────────────────────────────────────
GROQ_API_KEY = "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"  # REPLACE WITH YOUR KEY

client = Groq(api_key=GROQ_API_KEY)
MODEL  = "llama-3.3-70b-versatile"   # free tier, very capable


def match_resources(needs: list, have: list) -> str:
    """
    Match people who need things with people who have things.
    needs / have = list of Resource objects from the DB.
    """
    if not needs or not have:
        return "Not enough data to find matches yet. Post resources to get started."

    needs_text = "\n".join([
        f"- {n.sender_name} (device: {n.sender}) NEEDS: {n.need}"
        for n in needs if n.need
    ])
    have_text = "\n".join([
        f"- {h.sender_name} (device: {h.sender}) HAS: {h.have}"
        for h in have if h.have
    ])

    prompt = f"""You are an AI assistant in a disaster zone.
Your job: match people who need resources with people who have them.

PEOPLE WHO NEED HELP:
{needs_text}

PEOPLE WHO HAVE RESOURCES:
{have_text}

Find all possible matches. Reply ONLY in this format:
MATCH: [name/device who needs] → [name/device who has] ([item])

If multiple matches, list each on a new line.
If no matches found, reply: NO MATCHES FOUND

Be concise. Do not add any explanation."""

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=300,
            temperature=0.1
        )
        content = response.choices[0].message.content
        return content.strip() if content else "NO MATCHES FOUND"
    except Exception as e:
        return f"AI matcher unavailable: {str(e)}"


def triage_symptoms(symptoms: str) -> str:
    """Give first-aid guidance for described symptoms."""
    prompt = f"""You are a first-aid assistant in a disaster zone with no hospital access.

Patient symptoms: {symptoms}

Respond with:
1. SEVERITY: [Critical / Serious / Moderate / Minor]
2. IMMEDIATE STEPS: (3 bullet points, simple actions)
3. WARNING SIGNS: (1 line — when to escalate urgently)

Be very brief. Use simple language. No medical jargon."""

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=250,
            temperature=0.2
        )
        content = response.choices[0].message.content
        return content.strip() if content else "Triage information unavailable"
    except Exception as e:
        return f"Triage assistant unavailable: {str(e)}"


def translate_message(text: str, target_lang: str = "English") -> str:
    """
    Translate a message to target language.
    Supports: English, Kannada, Hindi, Tamil, Malayalam, Telugu
    """
    prompt = f"""Translate the following disaster message to {target_lang}.
Keep it brief and accurate. Return ONLY the translated text, nothing else.

Message: {text}"""

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=150,
            temperature=0.1
        )
        content = response.choices[0].message.content
        return content.strip() if content else text
    except Exception as e:
        return text  # return original if translation fails


def summarize_situation(messages: list, resources: list) -> str:
    """
    Generate a situation brief for rescue teams joining the mesh.
    """
    if not messages:
        return "No active SOS messages on the mesh yet."

    critical = [m for m in messages if m.priority == 1]
    rescue   = [m for m in messages if m.priority == 2]
    resource_needs = [r for r in resources if r.need]

    msg_summary = "\n".join([
        f"- [{m.type.upper()}] {m.content} (from {m.sender_name}, relay: {m.relay_path})"
        for m in messages[:10]
    ])

    prompt = f"""You are briefing a rescue team that just joined a disaster mesh network.

ACTIVE SOS MESSAGES ({len(messages)} total, {len(critical)} critical):
{msg_summary}

RESOURCE GAPS ({len(resource_needs)} unmet needs):
{chr(10).join([f'- {r.sender_name} needs: {r.need}' for r in resource_needs[:5]])}

Write a 3-sentence situation brief for the rescue team commander.
Include: total survivors, most critical needs, any resource gaps.
Be direct and factual."""

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
            temperature=0.2
        )
        content = response.choices[0].message.content
        return content.strip() if content else "No summary available"
    except Exception as e:
        return f"Situation summary unavailable: {str(e)}"