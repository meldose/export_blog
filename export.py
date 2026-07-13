import requests
from bs4 import BeautifulSoup
import pandas as pd
from tqdm import tqdm
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

BASE_URL = "https://www.ef-robotics.de"
BLOG_URL = f"{BASE_URL}/blog"
IMAGE_DIR = Path("images")
OUTPUT_CSV = Path("blog.csv")
REQUEST_DELAY_SECONDS = 0.2

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

session = requests.Session()
session.headers.update(HEADERS)


def fetch(url):
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r


def safe_slug(value):
    slug = "".join(ch if ch.isalnum() else "-" for ch in value.lower())
    slug = "-".join(part for part in slug.split("-") if part)
    return slug or "article"


def image_extension_from_url(url):
    path = urlparse(url).path.lower()
    suffix = Path(path).suffix
    if suffix in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}:
        return suffix
    return ".jpg"


def first_nonempty(*values):
    for value in values:
        if value:
            value = value.strip()
            if value:
                return value
    return ""


def extract_text(node):
    if not node:
        return ""
    return node.get_text(" ", strip=True)


def extract_first_attr(soup, selectors, attr):
    for selector in selectors:
        node = soup.select_one(selector)
        if node and node.get(attr):
            return node[attr].strip()
    return ""


def download_image(url, title, index):
    if not url:
        return ""

    IMAGE_DIR.mkdir(exist_ok=True)
    filename = f"{index:03d}_{safe_slug(title)[:80]}{image_extension_from_url(url)}"
    output_path = IMAGE_DIR / filename

    if not output_path.exists():
        r = fetch(url)
        output_path.write_bytes(r.content)

    return str(output_path)


def is_article_url(href):
    parsed = urlparse(urljoin(BASE_URL, href))
    return parsed.netloc == urlparse(BASE_URL).netloc and parsed.path.startswith("/post/")


def parse_blog_cards(soup):
    cards = []

    for card in soup.select(".blog34_item.w-dyn-item"):
        link = card.select_one('a[href*="/post/"]')
        if not link:
            continue

        article_url = urljoin(BASE_URL, link["href"])
        if not is_article_url(article_url):
            continue

        title = extract_text(card.select_one('[fs-cmsfilter-field="title"]'))
        categories = [
            extract_text(node)
            for node in card.select('[fs-cmsfilter-field="category"]')
            if extract_text(node)
        ]

        cards.append(
            {
                "url": article_url,
                "title": title,
                "category": ", ".join(categories),
            }
        )

    return cards


def get_article_listing_metadata():
    """Collect article links and category metadata from the blog listing."""

    article_metadata = {}

    page = 1

    while True:

        url = BLOG_URL if page == 1 else f"{BLOG_URL}?page={page}"

        print(f"Checking {url}")

        try:
            r = fetch(url)
        except requests.RequestException as e:
            print(f"Failed to load {url}: {e}")
            break

        soup = BeautifulSoup(r.text, "lxml")

        page_cards = parse_blog_cards(soup)
        if not page_cards:
            break

        new_links = [card for card in page_cards if card["url"] not in article_metadata]
        if not new_links:
            break

        for card in new_links:
            article_metadata[card["url"]] = {
                "Category": card["category"],
                "Title": card["title"],
            }

        page += 1
        time.sleep(REQUEST_DELAY_SECONDS)

    return article_metadata


def extract_article_metadata(soup):
    date = first_nonempty(
        extract_first_attr(
            soup,
            [
                'meta[property="article:published_time"]',
                'meta[name="publication_date"]',
                'meta[name="publish_date"]',
                'meta[itemprop="datePublished"]',
            ],
            "content",
        ),
        extract_text(soup.select_one("time")),
        extract_text(soup.select_one('[class*="date"]')),
    )

    author = first_nonempty(
        extract_first_attr(
            soup,
            [
                'meta[name="author"]',
                'meta[property="article:author"]',
                'meta[itemprop="author"]',
            ],
            "content",
        ),
        extract_text(soup.select_one('[rel="author"]')),
        extract_text(soup.select_one('[class*="author"]')),
    )

    image = extract_first_attr(
        soup,
        [
            'meta[property="og:image"]',
            'meta[name="twitter:image"]',
        ],
        "content",
    )

    return {
        "Published Date": date,
        "Author": author,
        "Image URL": image,
    }


def extract_article(url, index, listing_meta):

    r = fetch(url)

    soup = BeautifulSoup(r.text, "lxml")

    title = ""
    date = ""
    author = ""
    category = listing_meta.get("Category", "")
    image = ""
    content = ""
    content_root = soup.find("article") or soup.find("main") or soup.body

    title_tag = content_root.find("h1") if content_root else soup.find("h1")
    if title_tag:
        title = title_tag.get_text(strip=True)

    metadata = extract_article_metadata(soup)
    date = metadata["Published Date"]
    author = metadata["Author"]
    image = metadata["Image URL"]

    if not image:
        img = content_root.find("img") if content_root else soup.find("img")
        if img and img.get("src"):
            image = img["src"]

    if image.startswith("/"):
        image = BASE_URL + image

    paragraphs = content_root.find_all("p") if content_root else soup.find_all("p")

    body = []

    for p in paragraphs:
        if p.find_parent(["header", "footer", "nav", "aside", "form"]):
            continue

        txt = p.get_text(" ", strip=True)

        if len(txt) > 20:
            body.append(txt)

    content = "\n\n".join(body)

    local_image_path = download_image(image, title or "article", index)

    return {
        "Title": title,
        "URL": url,
        "Published Date": date,
        "Author": author,
        "Category": category,
        "Image URL": image,
        "Image File": local_image_path,
        "Content": content
    }


def main():

    print("Finding articles...")

    article_metadata = get_article_listing_metadata()
    links = sorted(article_metadata)

    print(f"Found {len(links)} articles")

    rows = []

    for index, link in enumerate(tqdm(links), start=1):

        try:
            rows.append(extract_article(link, index, article_metadata.get(link, {})))
        except Exception as e:
            print(link, e)

        time.sleep(REQUEST_DELAY_SECONDS)

    df = pd.DataFrame(rows)

    df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    print("Done!")
    print(df.head())


if __name__ == "__main__":
    main()
