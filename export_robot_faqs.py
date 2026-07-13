import csv
import json
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.ef-robotics.de"
OUTPUT_DIR = Path("robot_faq_exports")
AGGREGATE_CSV = OUTPUT_DIR / "robot_faqs.csv"
REQUEST_DELAY_SECONDS = 0.2
ROBOT_PATH_PREFIXES = (
    "/lieferroboter/",
    "/reinigungsroboter/",
    "/humanoideroboter/",
)

HEADERS = {
    "User-Agent": "Mozilla/5.0",
}

session = requests.Session()
session.headers.update(HEADERS)


def fetch(url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response


def safe_slug(value):
    slug = "".join(ch if ch.isalnum() else "-" for ch in value.lower())
    slug = "-".join(part for part in slug.split("-") if part)
    return slug or "robot"


def extract_text(node):
    if not node:
        return ""
    return " ".join(node.get_text(" ", strip=True).split())


def normalize_url(href):
    return urljoin(BASE_URL, href)


def robot_path_type(url):
    path = urlparse(url).path
    for prefix in ROBOT_PATH_PREFIXES:
        if path.startswith(prefix):
            return prefix.strip("/").split("/")[0]
    return ""


def is_robot_url(url):
    parsed = urlparse(url)
    if parsed.netloc and parsed.netloc != urlparse(BASE_URL).netloc:
        return False
    return any(parsed.path.startswith(prefix) for prefix in ROBOT_PATH_PREFIXES)


def discover_robot_urls():
    soup = BeautifulSoup(fetch(BASE_URL).text, "lxml")
    urls = set()

    for link in soup.select("a[href]"):
        href = link.get("href", "").strip()
        if not href:
            continue

        url = normalize_url(href)
        if is_robot_url(url):
            urls.add(url)

    return sorted(urls)


def extract_title(soup):
    return extract_text(soup.find("h1"))


def extract_faqs(soup):
    faq_components = soup.select(".faq11_component")
    for component in faq_components:
        rows = []
        for accordion in component.select(".faq11_accordion"):
            question = extract_text(accordion.select_one(".faq11_question"))
            answer = extract_text(accordion.select_one(".faq11_answer"))
            if question and answer:
                rows.append(
                    {
                        "question": question,
                        "answer": answer,
                    }
                )
        if rows:
            return rows

    return []


def export_robot(robot_url):
    soup = BeautifulSoup(fetch(robot_url).text, "lxml")
    title = extract_title(soup)
    faqs = extract_faqs(soup)
    category = robot_path_type(robot_url)
    path_slug = urlparse(robot_url).path.rstrip("/").split("/")[-1]
    folder_name = f"{category}_{path_slug}"
    robot_dir = OUTPUT_DIR / folder_name
    robot_dir.mkdir(parents=True, exist_ok=True)

    metadata = {
        "title": title,
        "url": robot_url,
        "category": category,
        "slug": path_slug,
        "faq_count": len(faqs),
    }

    (robot_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (robot_dir / "faqs.json").write_text(
        json.dumps(faqs, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    with (robot_dir / "faqs.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["question", "answer"])
        writer.writeheader()
        writer.writerows(faqs)

    return metadata, faqs


def write_aggregate(rows):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with AGGREGATE_CSV.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "robot_title",
                "robot_url",
                "category",
                "robot_slug",
                "faq_index",
                "question",
                "answer",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def main():
    print("Discovering robot pages...")
    robot_urls = discover_robot_urls()
    print(f"Found {len(robot_urls)} robot pages")

    aggregate_rows = []

    for robot_url in robot_urls:
        print(f"Exporting {robot_url}")
        metadata, faqs = export_robot(robot_url)
        for index, faq in enumerate(faqs, start=1):
            aggregate_rows.append(
                {
                    "robot_title": metadata["title"],
                    "robot_url": metadata["url"],
                    "category": metadata["category"],
                    "robot_slug": metadata["slug"],
                    "faq_index": index,
                    "question": faq["question"],
                    "answer": faq["answer"],
                }
            )
        time.sleep(REQUEST_DELAY_SECONDS)

    write_aggregate(aggregate_rows)
    print(f"Done. Exported FAQs for {len(robot_urls)} robot pages to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
