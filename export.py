import requests
from bs4 import BeautifulSoup
import pandas as pd
from tqdm import tqdm
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

BASE_URL = "https://www.ef-robotics.de"
BLOG_URL = f"{BASE_URL}/blog"
IMAGE_DIR = Path("ef_robotics_blog_images")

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


def get_article_links():
    """Collect all blog article links."""

    article_links = set()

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

        page_links = set()

        for a in soup.find_all("a", href=True):
            href = a["href"]

            if is_article_url(href):
                page_links.add(urljoin(BASE_URL, href))

        new_links = page_links - article_links
        if not new_links:
            break

        article_links.update(new_links)
        page += 1
        time.sleep(1)

    return sorted(article_links)


def extract_article(url, index):

    r = fetch(url)

    soup = BeautifulSoup(r.text, "lxml")

    title = ""
    date = ""
    author = ""
    category = ""
    image = ""
    content = ""
    content_root = soup.find("article") or soup.find("main") or soup.body

    title_tag = content_root.find("h1") if content_root else soup.find("h1")
    if title_tag:
        title = title_tag.get_text(strip=True)

    meta_date = content_root.find("time") if content_root else soup.find("time")
    if meta_date:
        date = meta_date.get_text(strip=True)

    meta_author = content_root.find(class_=lambda x: x and "author" in x.lower()) if content_root else soup.find(class_=lambda x: x and "author" in x.lower())
    if meta_author:
        author = meta_author.get_text(strip=True)

    meta_category = content_root.find(class_=lambda x: x and "category" in x.lower()) if content_root else soup.find(class_=lambda x: x and "category" in x.lower())
    if meta_category:
        category = meta_category.get_text(strip=True)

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

    links = get_article_links()

    print(f"Found {len(links)} articles")

    rows = []

    for index, link in enumerate(tqdm(links), start=1):

        try:
            rows.append(extract_article(link, index))
        except Exception as e:
            print(link, e)

        time.sleep(1)

    df = pd.DataFrame(rows)

    df.to_csv("ef_robotics_blog.csv", index=False, encoding="utf-8-sig")

    print("Done!")
    print(df.head())


if __name__ == "__main__":
    main()
