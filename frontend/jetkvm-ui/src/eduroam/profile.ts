type School = [number, string, string, string[]];
type Row = [number, number, string, string, number, string[], number[], string, boolean, string];
type Cert = [string, number, number];
interface CatalogData {
  seq: number;
  revision?: number;
  schools: School[];
  profiles: Row[];
  certs: Cert[];
}

let factory: Promise<CatalogData> | undefined;

export async function loadCatalog() {
  const opts = { mode: "same-origin", redirect: "error", cache: "no-store" } as const;
  factory ??= fetch("/static/eduroam.json", opts)
    .then(async response => {
      if (!response.ok) throw Error();
      return (await response.json()) as CatalogData;
    })
    .catch(err => {
      factory = undefined;
      throw err;
    });
  const base = await factory;
  const response = await fetch("/static/eduroam-current.json", opts);
  if (response.status === 204) return new Catalog(base);
  if (!response.ok) throw Error();
  const latest: Omit<CatalogData, "certs"> & { certs: (number | Cert)[] } = await response.json();
  if (!latest.revision || latest.seq < base.seq) throw Error();
  const certs = latest.certs.map(entry => {
    const cert = typeof entry === "number" ? base.certs[entry] : entry;
    if (!cert) throw Error();
    return cert;
  });
  return new Catalog({ ...latest, certs });
}

export class Catalog {
  get version() {
    return String(this.data.seq) + "." + (this.data.revision ?? 0);
  }
  private names = new Map<number, string>();
  private byRealm = new Map<string, Row[]>();
  private bySchool = new Map<number, Row[]>();
  private data: CatalogData;
  constructor(data: CatalogData) {
    this.data = data;
    for (const [sid, , name] of data.schools) this.names.set(sid, name);
    for (const row of data.profiles) {
      const [sid, , , realm] = row;
      if (!this.bySchool.has(sid)) this.bySchool.set(sid, []);
      this.bySchool.get(sid)!.push(row);
      if (!realm) continue;
      if (!this.byRealm.has(realm)) this.byRealm.set(realm, []);
      this.byRealm.get(realm)!.push(row);
    }
  }

  private unpack(
    [sid, id, label, realm, method, servers, refs, outer, confirm, caName]: Row,
    now: number,
  ): Profile {
    const { certs } = this.data;
    return {
      school: this.names.get(sid)!,
      id,
      label,
      realm,
      method,
      servers,
      outer,
      confirm,
      caName,
      ca: refs.map(ref => pem(certs[ref][0])).join(""),
      expired: refs.some(ref => now < certs[ref][1] || now > certs[ref][2]),
    };
  }

  match(realm: string, now = Date.now() / 1000) {
    return (this.byRealm.get(realm) ?? []).map(row => this.unpack(row, now));
  }

  findSchools(query: string) {
    const text = query.trim().toLowerCase();
    if (!text) return [];
    return this.data.schools
      .filter(([, , name]) => name.toLowerCase().includes(text))
      .sort((a, b) => a[2].length - b[2].length)
      .slice(0, 8)
      .map(([id, country, name, issues]) => {
        const rows = this.bySchool.get(id) ?? [];
        return {
          id,
          country,
          name,
          issues,
          realms: [...new Set(rows.map(row => row[3]).filter(Boolean))],
          manual: rows.filter(row => !row[3]).map(row => this.unpack(row, Date.now() / 1000)),
        };
      });
  }
}

export function defaultProfile(options: Profile[]) {
  const first = options[0];
  return first && !first.confirm && options.every(o => o.id === first.id) ? "0" : "";
}

export function allowedServer(profile: Profile, server: string) {
  if (!domain(server)) return false;
  return profile.servers.some(name =>
    name.startsWith("*.") ? server.slice(server.indexOf(".")) === name.slice(1) : name === server,
  );
}

export const methods = [
  "",
  "PEAP · MSCHAPv2",
  "TTLS · PAP",
  "TTLS · MSCHAPv2",
  "TTLS · EAP-MSCHAPv2",
];
export interface Profile {
  id?: number;
  confirm?: boolean;
  caName?: string;
  school: string;
  label: string;
  realm: string;
  method: number;
  servers: string[];
  outer: string;
  ca: string;
  expired: boolean;
}
export function domain(value: string) {
  return (
    value.length <= 253 &&
    value.includes(".") &&
    value.split(".").every(label => /^[a-z\d](?:[a-z\d-]{0,61}[a-z\d])?$/i.test(label))
  );
}

export function realmOf(account: string) {
  const parts = account.trim().split("@");
  return parts.length === 2 && parts[0] && !/\s/.test(parts[0]) && domain(parts[1])
    ? parts[1].toLowerCase()
    : "";
}

function pem(der: string) {
  return (
    "-----BEGIN CERTIFICATE-----\n" +
    der.match(/.{1,64}/g)!.join("\n") +
    "\n-----END CERTIFICATE-----\n"
  );
}

const field = (parent: Element, selector: string) =>
  parent.querySelector(selector)?.textContent?.trim() ?? "";

export function parseCAT(xml: string): Profile {
  if (xml.length > 2_000_000 || /<!DOCTYPE|<!ENTITY/i.test(xml) || xml.includes("\0"))
    throw Error();
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  const providers = doc.querySelectorAll("EAPIdentityProvider");
  if (doc.querySelector("parsererror") || providers.length !== 1) throw Error();
  const provider = providers[0];
  if (
    ![...provider.querySelectorAll("CredentialApplicability > IEEE80211 > SSID")].some(
      node => node.textContent === "eduroam",
    )
  )
    throw Error();
  for (const auth of provider.querySelectorAll("AuthenticationMethods > AuthenticationMethod")) {
    const type = field(auth, ":scope > EAPMethod > Type");
    const inner = field(auth, "InnerAuthenticationMethod > EAPMethod > Type");
    const nonEap = field(auth, "InnerAuthenticationMethod > NonEAPAuthMethod > Type");
    const method =
      type === "25" && inner === "26" && !nonEap
        ? 1
        : type === "21" && inner === "26" && !nonEap
          ? 4
          : type === "21" && !inner
            ? ({ "1": 2, "3": 3 } as Record<string, number>)[nonEap]
            : 0;
    if (!method || auth.querySelectorAll("InnerAuthenticationMethod").length !== 1) continue;
    const realm = (
      field(auth, "ClientSideCredential > InnerIdentitySuffix") ||
      provider.getAttribute("ID") ||
      ""
    )
      .replace(/^@/, "")
      .toLowerCase();
    const outer = field(auth, "ClientSideCredential > OuterIdentity");
    const servers = [
      ...new Set(
        [...auth.querySelectorAll("ServerSideCredential > ServerID")].map(node =>
          node.textContent!.trim().toLowerCase(),
        ),
      ),
    ];
    if (!domain(realm) || !servers.length || !servers.every(domain)) throw Error();
    const ca = [...auth.querySelectorAll("ServerSideCredential > CA")]
      .map(node => {
        const b64 = node.textContent!.replace(/\s/g, "");
        if (
          b64.length > 12000 ||
          (node.getAttribute("encoding") || "base64") !== "base64" ||
          (node.getAttribute("format") || "X.509") !== "X.509"
        )
          throw Error();
        const der = atob(b64);
        if (
          der.length < 128 ||
          der.charCodeAt(0) !== 48 ||
          der.charCodeAt(1) !== 130 ||
          4 + 256 * der.charCodeAt(2) + der.charCodeAt(3) !== der.length
        )
          throw Error();
        return pem(btoa(der));
      })
      .join("");
    if (!ca || ca.length > 8192) throw Error();
    return {
      school: field(provider, "ProviderInfo > DisplayName") || realm,
      label: "",
      realm,
      method,
      servers,
      outer,
      ca,
      expired: false,
    };
  }
  throw Error();
}

export function makeRequest(
  profile: Profile,
  server: string,
  account: string,
  password: string,
  remember: boolean,
) {
  const username = account.trim();
  const outer = profile.outer || username;
  const timestamp = Math.floor(Date.now() / 1000);
  const fits = (text: string, size: number) =>
    text.length > 0 && !text.includes("\0") && new TextEncoder().encode(text).length <= size;
  if (
    profile.expired ||
    !allowedServer(profile, server) ||
    !domain(profile.realm) ||
    realmOf(username) !== profile.realm ||
    !methods[profile.method] ||
    !fits(username, 127) ||
    !fits(outer, 127) ||
    !/^([^\s@]*)@[^@]+$/.test(outer) ||
    !domain(outer.split("@")[1]) ||
    !fits(password, 128) ||
    !fits(profile.ca, 8192) ||
    timestamp < 1735689600 ||
    timestamp >= 4102444800
  )
    throw Error();
  return {
    method: profile.method,
    timestamp,
    username,
    outer,
    password,
    remember,
    server,
    ca: profile.ca,
  };
}
