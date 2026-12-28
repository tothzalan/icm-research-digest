// Optional: set your Cloudflare R2 public bucket URL here (e.g. "https://pub-xxxx.r2.dev")
// You can also pass ?r2=https://... in the URL or set it directly in the UI.
window.ICM_CONFIG = {
  r2BaseUrl: "https://pub-697d075f744e48518cd8b4223fd4b1fc.r2.dev",
  knownRuns: ["52320244315"],
  stages: [
    "01_generate_labs",
    "02_crawl_blogs",
    "03_filter_articles",
    "04_generate_digest",
  ],
};
