const corporationId = "https://statline.dev/#corporation";
const schema = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Corporation",
      "@id": corporationId,
      name: "StatLine, Inc.",
      legalName: "StatLine, Inc.",
      sameAs: ["https://www.linkedin.com/company/statline-inc/", "https://github.com/StatLineInc"],
    },
    {
      "@type": "WebSite",
      "@id": "https://statline.dev/#website",
      name: "StatLine",
      url: "https://statline.dev/",
      publisher: { "@id": corporationId },
    },
    {
      "@type": "SoftwareApplication",
      "@id": "https://statline.dev/#software",
      name: "StatLine",
      url: "https://statline.dev/",
      applicationCategory: "DeveloperApplication",
      description: "Public-source scoring infrastructure with adapters, portable StatPacks, and one engine for Python, local tools, and the API.",
      publisher: { "@id": corporationId },
    },
  ],
};

export function ProductStructuredData() {
  return <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(schema).replace(/</g, "\\u003c") }} />;
}
