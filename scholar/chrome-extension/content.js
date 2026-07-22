"use strict";

const SCHOLAR_ORIGIN = "https://scholar.google.com";

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type === "scholar.extract") sendCurrentPage();
});

if (["/scholar", "/citations"].includes(location.pathname) || location.pathname.startsWith("/sorry")) {
  sendCurrentPage();
}

function sendCurrentPage() {
  try {
    chrome.runtime.sendMessage({ type: "scholar.page", result: readPage() });
  } catch (_error) {
    chrome.runtime.sendMessage({ type: "scholar.page", result: { status: "error" } });
  }
}

function readPage() {
  const bodyText = clean(document.body?.innerText || "").toLowerCase();
  if (
    location.pathname.startsWith("/sorry") ||
    document.querySelector("#gs_captcha") ||
    bodyText.includes("unusual traffic") ||
    bodyText.includes("not a robot")
  ) {
    return { status: "human_verification_required" };
  }
  let payload;
  if (document.querySelector("#gsc_oci_title")) payload = parseProfileArticle();
  else if (document.querySelector("#gsc_prf_in")) payload = parseAuthorProfile();
  else if (document.querySelector(".gs_ai_chpr")) payload = parseAuthorSearch();
  else if (document.querySelector(".gs_citr")) payload = parseCitationBundle();
  else if (document.querySelector("#gs_res_ccl") || bodyText.includes("did not match")) payload = parseSearchPage();
  else return { status: "error" };
  return { status: "completed", payload };
}

function parseSearchPage() {
  const items = [...document.querySelectorAll("div.gs_r.gs_or")].map((node, index) => {
    const id = node.dataset.cid || node.dataset.did;
    const titleNode = node.querySelector("h3.gs_rt");
    if (!id || !titleNode) throw new Error("Scholar result omitted required fields");
    const titleLink = titleNode.querySelector("a");
    const metadataNode = node.querySelector("div.gs_a");
    const metadata = text(metadataNode);
    const footer = [...node.querySelectorAll("div.gs_fl")].find((item) => item.classList.contains("gs_flb"));
    let clusterId = null;
    let citedByCount = null;
    let citedByUrl = null;
    let relatedUrl = null;
    let versionsCount = null;
    let versionsUrl = null;
    let cachedUrl = null;
    for (const link of footer?.querySelectorAll("a") || []) {
      const href = absolute(link.getAttribute("href"));
      const params = href ? new URL(href).searchParams : null;
      if (params?.has("cites")) {
        const raw = params.get("cites").split(",", 1)[0];
        if (/^\d+$/.test(raw)) clusterId ||= raw;
        citedByCount = firstInt(text(link));
        citedByUrl = href;
      } else if (params?.has("cluster")) {
        const raw = params.get("cluster");
        if (/^\d+$/.test(raw)) clusterId = raw;
        versionsCount = firstInt(text(link));
        versionsUrl = href;
      } else if (params?.get("q")?.startsWith("related:")) {
        relatedUrl = href;
      } else if (href && new URL(href).hostname === "scholar.googleusercontent.com") {
        cachedUrl = href;
      }
    }
    const authorLinks = new Map();
    for (const link of metadataNode?.querySelectorAll("a") || []) {
      const href = absolute(link.getAttribute("href"));
      const user = href ? new URL(href).searchParams.get("user") : null;
      const name = text(link);
      if (name && user) authorLinks.set(name, { name, profile_id: user, profile_url: href });
    }
    const authorText = metadata.split(" - ", 1)[0].replaceAll("…", "");
    const names = authorText.split(",").map((item) => clean(item)).filter(Boolean);
    const authors = names.length
      ? names.map((name) => authorLinks.get(name) || { name, profile_id: null, profile_url: null })
      : [...authorLinks.values()];
    const yearMatch = metadata.match(/(?<!\d)(1[5-9]\d{2}|20\d{2})(?!\d)/);
    return {
      id,
      result_kind: titleLink ? "article" : "citation",
      title: text(titleLink || titleNode).replace(/^\[(?:CITATION|BOOK|PDF|HTML)\]\s*/i, ""),
      result_url: titleLink ? absolute(titleLink.getAttribute("href")) : null,
      authors,
      publication_info: metadata.includes(" - ") ? clean(metadata.split(" - ").slice(1).join(" - ")) || null : metadata || null,
      year: yearMatch ? Number(yearMatch[1]) : null,
      snippet: optionalText(node.querySelector("div.gs_rs")),
      cluster_id: clusterId,
      cited_by_count: citedByCount,
      cited_by_url: citedByUrl,
      related_url: relatedUrl,
      versions_count: versionsCount,
      versions_url: versionsUrl,
      access_links: [...node.querySelectorAll("div.gs_ggs a")].map(parseAccessLink).filter(Boolean),
      cached_url: cachedUrl,
      position: integerOr(node.dataset.rp, index)
    };
  });
  const status = document.querySelector("#gs_ab_md, #gs_ab_mdw");
  const totalMatch = text(status).match(/(?:About\s+)?([0-9][0-9,]*)\s+results/i);
  let nextStart = null;
  for (const link of document.querySelectorAll("a")) {
    if (!link.querySelector(".gs_ico_nav_next")) continue;
    const href = absolute(link.getAttribute("href"));
    const raw = href ? new URL(href).searchParams.get("start") : null;
    if (/^\d+$/.test(raw || "")) nextStart = Number(raw);
  }
  return {
    kind: "search_page",
    items,
    estimated_total: totalMatch ? Number(totalMatch[1].replaceAll(",", "")) : null,
    next_start: nextStart
  };
}

function parseAuthorSearch() {
  const items = [...document.querySelectorAll("div.gs_ai_chpr")].map((card) => {
    const link = card.querySelector("h3.gs_ai_name a");
    const href = absolute(link?.getAttribute("href"));
    const id = href ? new URL(href).searchParams.get("user") : null;
    if (!link || !href || !id) return null;
    return {
      id,
      name: text(link),
      profile_url: href,
      affiliation: optionalText(card.querySelector("div.gs_ai_aff")),
      verified_email_domain: verifiedDomain(text(card.querySelector("div.gs_ai_eml"))),
      interests: [...card.querySelectorAll("div.gs_ai_int a")].map(text).filter(Boolean),
      cited_by_count: firstInt(text(card.querySelector("div.gs_ai_cby"))),
      image_url: absolute(card.querySelector("img")?.getAttribute("src"))
    };
  }).filter(Boolean);
  let nextToken = null;
  for (const link of document.querySelectorAll("a")) {
    const href = absolute(link.getAttribute("href"));
    const token = href ? new URL(href).searchParams.get("after_author") : null;
    if (token) nextToken = token;
  }
  return { kind: "author_search_page", items, next_token: nextToken };
}

function parseAuthorProfile() {
  const name = text(document.querySelector("#gsc_prf_in"));
  if (!name) throw new Error("Scholar profile omitted name");
  const lines = [...document.querySelectorAll("div.gsc_prf_il")];
  const verification = document.querySelector("#gsc_prf_ivh");
  const homepage = [...(verification?.querySelectorAll("a") || [])]
    .map((link) => absolute(link.getAttribute("href")))
    .find(Boolean) || null;
  const metrics = [...document.querySelectorAll("#gsc_rsb_st tr")].map((row) => {
    const values = row.querySelectorAll("td.gsc_rsb_std");
    const all = values.length >= 2 ? firstInt(text(values[0])) : null;
    const recent = values.length >= 2 ? firstInt(text(values[1])) : null;
    const metricName = text(row.querySelector("td.gsc_rsb_sc1"));
    return metricName && all !== null && recent !== null ? { name: metricName, all, recent } : null;
  }).filter(Boolean);
  const publications = [...document.querySelectorAll("tr.gsc_a_tr")].map((row) => {
    const link = row.querySelector("a.gsc_a_at");
    const href = absolute(link?.getAttribute("href"));
    const id = href ? new URL(href).searchParams.get("citation_for_view") : null;
    if (!link || !href || !id) return null;
    const gray = row.querySelectorAll("div.gs_gray");
    const cited = row.querySelector("a.gsc_a_ac");
    return {
      id,
      title: text(link),
      detail_url: href,
      authors: gray[0] ? text(gray[0]) || null : null,
      publication: gray[1] ? text(gray[1]) || null : null,
      year: firstInt(text(row.querySelector("td.gsc_a_y"))),
      cited_by_count: firstInt(text(cited)),
      cited_by_url: absolute(cited?.getAttribute("href"))
    };
  }).filter(Boolean);
  const coauthors = [...document.querySelectorAll(".gsc_rsb_aa")].map((card) => {
    const link = [...card.querySelectorAll("a")].find((item) => {
      const href = absolute(item.getAttribute("href"));
      return href && new URL(href).searchParams.has("user");
    });
    const href = absolute(link?.getAttribute("href"));
    return link && href ? {
      name: text(link),
      profile_id: new URL(href).searchParams.get("user"),
      profile_url: href
    } : null;
  }).filter((item) => item?.name);
  const more = document.querySelector("#gsc_bpf_more");
  return {
    kind: "author_profile",
    name,
    affiliation: lines[0] ? text(lines[0]) || null : null,
    verified_email_domain: verifiedDomain(text(verification)),
    homepage_url: homepage,
    image_url: absolute(document.querySelector("#gsc_prf_pup-img")?.getAttribute("src")),
    interests: [...document.querySelectorAll("#gsc_prf_int a")].map(text).filter(Boolean),
    metrics,
    citations_per_year: yearCounts(".gsc_g_t", ".gsc_g_al"),
    publications,
    coauthors,
    has_more: Boolean(more && !more.disabled && !more.hasAttribute("disabled"))
  };
}

function parseProfileArticle() {
  const titleNode = document.querySelector("#gsc_oci_title");
  const title = text(titleNode);
  if (!title) throw new Error("Scholar article omitted title");
  const fields = [];
  let description = null;
  let citedByCount = null;
  let citedByUrl = null;
  let clusterIds = [];
  for (const row of document.querySelectorAll("div.gs_scl")) {
    const name = text([...row.children].find((item) => item.classList.contains("gsc_oci_field")));
    const valueNode = [...row.children].find((item) => item.classList.contains("gsc_oci_value"));
    const value = text(valueNode);
    if (!name || !valueNode) continue;
    if (name === "Description") description = value || null;
    else if (name === "Total citations") {
      const link = [...valueNode.querySelectorAll("a")].find((item) => {
        const href = absolute(item.getAttribute("href"));
        return href && new URL(href).searchParams.has("cites");
      });
      citedByUrl = absolute(link?.getAttribute("href"));
      citedByCount = firstInt(text(link));
      const raw = citedByUrl ? new URL(citedByUrl).searchParams.get("cites") : "";
      clusterIds = (raw || "").split(",").filter((item) => /^\d+$/.test(item));
    } else if (name !== "Scholar articles" && value) fields.push({ name, value });
  }
  return {
    kind: "profile_article",
    title,
    result_url: absolute(titleNode.querySelector("a")?.getAttribute("href")),
    fields,
    description,
    cited_by_count: citedByCount,
    cited_by_url: citedByUrl,
    cluster_ids: clusterIds,
    citations_per_year: yearCounts(".gsc_oci_g_t", ".gsc_oci_g_al"),
    access_links: [...document.querySelectorAll("#gsc_oci_title_gg a")].map(parseAccessLink).filter(Boolean)
  };
}

function parseCitationBundle() {
  const formatted = [...document.querySelectorAll("tr")].map((row) => {
    const style = text(row.querySelector("th.gs_cith"));
    const value = text(row.querySelector("div.gs_citr"));
    return style && value ? { style, text: value } : null;
  }).filter(Boolean);
  const known = new Set(["bibtex", "endnote", "refman", "refworks"]);
  const exports = [...document.querySelectorAll("a.gs_citi")].map((link) => {
    const format = text(link).toLowerCase();
    const url = absolute(link.getAttribute("href"));
    return known.has(format) && url && new URL(url).hostname === "scholar.googleusercontent.com"
      ? { format, url }
      : null;
  }).filter(Boolean);
  if (!formatted.length || !exports.length) throw new Error("Scholar citation dialog omitted formats");
  return { kind: "citation_bundle", formatted, exports };
}

function parseAccessLink(link) {
  const label = text(link);
  const url = absolute(link.getAttribute("href"));
  if (!label || !url) return null;
  const match = label.match(/^\[([^\]]+)\]\s*(.*)$/);
  return {
    label,
    url,
    source: match ? (match[2] || new URL(url).hostname) : new URL(url).hostname,
    format: match ? match[1].toLowerCase() : null
  };
}

function yearCounts(yearSelector, countSelector) {
  const years = [...document.querySelectorAll(yearSelector)].map((node) => firstInt(text(node)));
  const counts = [...document.querySelectorAll(countSelector)].map((node) => firstInt(text(node)));
  return years.map((year, index) => (
    year !== null && counts[index] !== null ? { year, count: counts[index] } : null
  )).filter(Boolean);
}

function verifiedDomain(value) {
  return value.match(/Verified email at\s+([^\s-]+)/i)?.[1]?.toLowerCase() || null;
}

function absolute(value) {
  if (!value || value.startsWith("javascript:")) return null;
  try {
    const url = new URL(value, SCHOLAR_ORIGIN);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch (_error) {
    return null;
  }
}

function text(node) {
  return clean(node?.textContent || "");
}

function optionalText(node) {
  return text(node) || null;
}

function clean(value) {
  return String(value).replaceAll("\u00a0", " ").replace(/\s+/g, " ").trim();
}

function firstInt(value) {
  const match = String(value).match(/([0-9][0-9,]*)/);
  return match ? Number(match[1].replaceAll(",", "")) : null;
}

function integerOr(value, fallback) {
  return /^\d+$/.test(value || "") ? Number(value) : fallback;
}
