import { useEffect, useRef, useState } from "react";
import {
  LuCheck,
  LuChevronDown,
  LuGraduationCap,
  LuLock,
  LuSearch,
  LuRefreshCw,
  LuUpload,
} from "react-icons/lu";

import { Button } from "@components/Button";
import InputField, { FieldError, InputFieldWithLabel } from "@components/InputField";
import Modal from "@components/Modal";
import { useJsonRpc } from "@hooks/useJsonRpc";
import { m } from "@localizations/messages";
import { getLocale } from "@localizations/runtime.js";

import {
  allowedServer,
  defaultProfile,
  loadCatalog,
  type Catalog,
  makeRequest,
  methods,
  parseCAT,
  realmOf,
  type Profile,
} from "./profile";
import { installCatalog } from "./update";

interface Props {
  accessPoint: boolean;
  onClose: () => void;
  onSaved: () => void;
}

export default function EduroamDialog({ accessPoint, onClose, onSaved }: Props) {
  const zh = getLocale().startsWith("zh");
  const t = (en: string, cn: string) => (zh ? cn : en);
  const { send } = useJsonRpc();
  const password = useRef<HTMLInputElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const [user, setUser] = useState("");
  const [manual, setManual] = useState(false);
  const [search, setSearch] = useState("");
  const [custom, setCustom] = useState<Profile | null>(null);
  const [choice, setChoice] = useState("");
  const [selected, setSelected] = useState("");
  const [remember, setRemember] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [updating, setUpdating] = useState(false);
  const [updateStatus, setUpdateStatus] = useState("");
  const updateFile = useRef<HTMLInputElement>(null);
  const [failedLoad, setFailedLoad] = useState(false);
  useEffect(() => {
    let active = true;
    void loadCatalog().then(
      data => {
        if (active) setCatalog(data);
      },
      () => {
        if (active) setFailedLoad(true);
      },
    );
    return () => {
      active = false;
    };
  }, []);
  const realm = realmOf(user);
  const options = custom ? [custom] : (catalog?.match(realm) ?? []);
  const activeChoice = choice || defaultProfile(options);
  const profile = custom ?? (activeChoice ? options[Number(activeChoice)] : null);
  const wildcard = profile?.servers.some(name => name.startsWith("*."));
  const server = !wildcard && profile?.servers.length === 1 ? profile.servers[0] : selected;
  const results = catalog?.findSchools(search) ?? [];
  const mismatch = Boolean(profile && realm && profile.realm !== realm);
  const ready = Boolean(
    profile && realm && allowedServer(profile, server) && !mismatch && !profile.expired,
  );
  const fallback =
    manual ||
    (!custom && (failedLoad || Boolean(catalog && realm && !options.length))) ||
    Boolean(profile?.expired);
  const reasons: Record<string, string> = {
    missing: t("Official file unavailable", "官方配置暂时无法下载"),
    xml: t("Unreadable CAT file", "官方配置文件无法解析"),
    letswifi: t("Institution sign-in required", "需要学校登录授权"),
    webview: t("Web setup required", "需要网页配置"),
    "client-cert": t("Personal certificate required", "需要个人证书"),
    ca: t("No usable CA certificate", "缺少可用的 CA 证书"),
    server: t("No usable server name", "缺少可用的服务器域名"),
    identity: t("Unsupported identity format", "账号格式不受支持"),
    eap: t("Unsupported EAP method", "认证方式不受支持"),
    ssid: t("Other Wi-Fi network", "用于其他无线网络"),
    capacity: t("Certificate too large", "证书超出设备容量"),
  };
  const caption = (o: Profile) =>
    [o.label, methods[o.method], o.caName].filter(Boolean).join(" · ");
  const selectClass =
    "h-9 w-full rounded-lg border border-line-strong bg-control px-2 text-[13px] text-ink";
  const clear = () => {
    if (password.current) password.current.value = "";
    setError("");
    setSelected("");
    setChoice("");
  };
  const update = async (input?: File) => {
    if (pending || updating) return;
    clear();
    setUpdating(true);
    setUpdateStatus(
      input
        ? t("Verifying file…", "正在验证文件…")
        : t("Checking signed presets…", "正在检查签名预设包…"),
    );
    let installed = false;
    try {
      const status = await installCatalog(input);
      installed = true;
      const next = await loadCatalog();
      setCatalog(next);
      setCustom(null);
      setFailedLoad(false);
      setUpdateStatus(
        status === "current"
          ? t("Up to date.", "已是最新版本。")
          : t(
              "Updated. Reconnect to apply the new profile.",
              "更新完成。重新配网后，新配置才会用于连接。",
            ),
      );
    } catch (e) {
      const reason = e instanceof Error ? e.message : "";
      if (installed) {
        setCatalog(null);
        setFailedLoad(true);
        setUpdateStatus(t("Reopen this page to reload presets.", "请重新打开页面加载预设。"));
      } else if (reason === "login") {
        setUpdateStatus(t("Sign in to the device again.", "请重新登录设备。"));
      } else if (reason === "older") {
        setUpdateStatus(t("Older version rejected.", "已拒绝旧版本。"));
      } else if (["format", "signature"].includes(reason)) {
        setUpdateStatus(
          t("Invalid file or signature. Existing presets kept.", "文件或签名无效，已保留原预设。"),
        );
      } else {
        setUpdateStatus(
          t(
            "Update failed. Check the connection or import latest.jkc.",
            "更新失败，请检查网络或导入 latest.jkc。",
          ),
        );
      }
    } finally {
      setUpdating(false);
    }
  };

  const loadFile = async (input: File) => {
    clear();
    try {
      if (input.size > 2_000_000) throw Error();
      const next = parseCAT(await input.text());
      setCustom(next);
      setManual(false);
      setSearch("");
    } catch {
      setError(
        t(
          "Unsupported CAT profile. Check the CA, server and EAP method.",
          "无法使用该配置，请检查 CA、服务器和认证方式。",
        ),
      );
    }
  };

  const submit = async () => {
    if (pending || updating || !profile || !ready) return;
    const failed = () => {
      setPending(false);
      setError(
        t(
          "No response. Check the Mini W display before retrying.",
          "设备没有响应，请先查看 Mini W 屏幕，再决定是否重试。",
        ),
      );
    };
    try {
      const params = makeRequest(profile, server, user, password.current?.value ?? "", remember);
      setError("");
      setPending(true);
      if (password.current) password.current.value = "";
      const sent = await send(
        "saveEduroam",
        params,
        response => {
          setPending(false);
          if ("error" in response) return setError(response.error.message);
          if (response.result !== true) return failed();
          onSaved();
        },
        { ms: 12000, onTimeout: failed },
      );
      if (!sent) failed();
    } catch {
      setPending(false);
      setError(
        t(
          "Check your username, password length, profile and clock.",
          "请检查账号、密码长度、配置和电脑时间。",
        ),
      );
    }
  };

  return (
    <Modal
      open
      onClose={() => {
        if (!pending && !updating) onClose();
      }}
    >
      <form
        data-testid="eduroam-form"
        autoComplete="off"
        className="pointer-events-auto mx-auto w-full max-w-[440px] rounded-2xl bg-column p-5 text-left text-[13px] leading-5 text-ink-muted shadow-panel"
        onSubmit={e => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="flex items-center gap-3">
          <div className="rounded-xl bg-blue-50 p-2.5 text-blue-700 dark:bg-blue-950 dark:text-blue-300">
            <LuGraduationCap className="size-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-ink">eduroam</h2>
            <p>{t("Use your home institution’s Wi-Fi account.", "使用所属学校的无线网络账号。")}</p>
          </div>
        </div>
        <div className="mt-4 rounded-xl border border-line px-3 py-2 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {t("Presets", "预设库")} · {catalog?.version ?? "—"}
            </span>
            <button
              type="button"
              onClick={() => void update()}
              disabled={updating || pending || !catalog}
              className="inline-flex items-center gap-1 font-medium text-accent disabled:opacity-50"
            >
              <LuRefreshCw className={updating ? "size-3.5 animate-spin" : "size-3.5"} />
              {t("Update presets", "一键更新预设库")}
            </button>
          </div>
          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
            <span>{t("Download via this browser · GitHub", "由本浏览器从 GitHub 下载")}</span>
            <button
              type="button"
              className="text-accent disabled:opacity-50"
              disabled={pending || updating || !catalog}
              onClick={() => updateFile.current?.click()}
            >
              {t("Import .jkc", "导入 .jkc")}
            </button>
          </div>
          <input
            hidden
            type="file"
            ref={updateFile}
            accept=".jkc"
            onChange={e => {
              const first = e.target.files?.[0];
              e.target.value = "";
              if (first) void update(first);
            }}
          />
          {updateStatus && (
            <p className="mt-2 leading-5 text-ink" role="status">
              {updateStatus}
            </p>
          )}
        </div>
        <fieldset className="mt-4 space-y-3" disabled={pending || updating}>
          <InputFieldWithLabel
            size="SM"
            id="eduroam-account"
            label={t("Institutional username", "学校账号")}
            autoFocus
            required
            autoCapitalize="none"
            spellCheck={false}
            autoComplete="off"
            placeholder="username@university.edu"
            value={user}
            onChange={e => {
              if (password.current) password.current.value = "";
              if (realmOf(e.target.value) !== realm) {
                clear();
                if (custom?.id) setCustom(null);
              }
              setUser(e.target.value);
            }}
          />
          {!custom && !catalog && (
            <p role="status">
              {failedLoad
                ? t(
                    "Preset data unavailable. Reinstall the matching catalog or import your CAT file.",
                    "预设库缺失或校验失败，请刷入配套预设库或导入官方 CAT 文件。",
                  )
                : t("Loading presets from Mini W…", "正在从 Mini W 读取离线预设…")}
            </p>
          )}
          {!custom && (options.length > 1 || options[0]?.confirm) && (
            <select
              className={selectClass}
              aria-label={t("Profile", "配置")}
              value={activeChoice}
              onChange={e => {
                clear();
                setChoice(e.target.value);
              }}
            >
              <option value="">{t("Choose your profile", "选择所属学校或身份")}</option>
              {options.map((o, i) => (
                <option key={i} value={i}>
                  {o.school} · {caption(o)}
                </option>
              ))}
            </select>
          )}
          {profile && (
            <div
              className="space-y-1 rounded-xl border border-line bg-surface p-3"
              aria-live="polite"
            >
              <div className="flex items-center gap-2 font-semibold text-ink">
                {ready && <LuCheck className="size-4 shrink-0 text-emerald-600" />}
                <span className="break-words">{profile.school}</span>
              </div>
              <p>
                {methods[profile.method]} · {profile.realm}
              </p>
              {profile.caName && <p className="break-words">CA · {profile.caName}</p>}
              {wildcard ? (
                <div className="space-y-1">
                  <label htmlFor="eduroam-server" className="break-all">
                    {t(
                      "Enter the exact server specified by your institution",
                      "请输入学校指定的完整认证服务器域名",
                    )}{" "}
                    · {profile.servers.join(", ")}
                  </label>
                  <input
                    id="eduroam-server"
                    className={selectClass}
                    value={selected}
                    autoComplete="off"
                    spellCheck={false}
                    onChange={e => {
                      if (password.current) password.current.value = "";
                      setSelected(e.target.value.trim().toLowerCase());
                    }}
                  />
                </div>
              ) : profile.servers.length === 1 ? (
                <p className="flex items-start gap-1.5 break-all">
                  <LuLock className="mt-1 size-3 shrink-0" />
                  {server}
                </p>
              ) : (
                <select
                  value={selected}
                  className={selectClass}
                  aria-label={t("Authentication server", "认证服务器")}
                  onChange={e => {
                    if (password.current) password.current.value = "";
                    setSelected(e.target.value);
                  }}
                >
                  <option value="">
                    {t("Select an authentication server", "选择学校指定的认证服务器")}
                  </option>
                  {profile.servers.map(s => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              )}
              {custom && (
                <button
                  type="button"
                  className="text-accent hover:underline"
                  onClick={() => {
                    clear();
                    setCustom(null);
                  }}
                >
                  {custom.id
                    ? t("Remove manual selection", "移除手选配置")
                    : t("Remove imported file", "移除导入的配置")}
                </button>
              )}
              {mismatch && (
                <FieldError error={t("Account suffix does not match.", "账号后缀与配置不符。")} />
              )}
              {profile.expired && (
                <FieldError
                  error={t(
                    "Check the date or import updated certificates.",
                    "请检查时间或导入最新证书。",
                  )}
                />
              )}
            </div>
          )}
          {!custom && catalog && realm && options.length === 0 && (
            <p role="status">
              {t(
                "No preset for this suffix. Search by name or import an official CAT file.",
                "这个后缀没有对应预设。请按学校名称查找或导入官方 CAT 配置。",
              )}
            </p>
          )}
          <details open={!!fallback} onToggle={e => setManual(e.currentTarget.open)}>
            <summary className="flex cursor-pointer list-none items-center justify-between text-accent">
              {t("Find an institution or import a profile", "查找学校或导入配置")}
              <LuChevronDown className="size-4" />
            </summary>
            <div className="mt-2 space-y-2">
              <InputField
                size="SM"
                aria-label={t("Find institution", "查找学校")}
                autoComplete="off"
                LeadingElm={<LuSearch className="size-3.5" />}
                value={search}
                placeholder={t("Search by institution name", "按学校名称搜索")}
                onChange={e => setSearch(e.target.value)}
              />
              {search.trim() && (
                <div className="max-h-36 divide-y divide-line overflow-y-auto rounded-lg border border-line px-2.5">
                  {results.map(s => (
                    <div className="py-2" key={s.id}>
                      <p className="font-medium text-ink">
                        {s.name} · {s.country}
                      </p>
                      {!!s.realms.length && <p>{s.realms.map(r => "@" + r).join(" · ")}</p>}
                      {s.issues.length > 0 && (
                        <p className="text-xs">
                          {s.issues
                            .map(code => reasons[code] ?? t("Check CAT", "请核对官方配置"))
                            .join(" · ")}
                        </p>
                      )}
                      {s.manual.length > 0 && (
                        <p>
                          {t(
                            "No account suffix published. Verify your institution before selecting.",
                            "未公布账号后缀，选择前请核实所属学校。",
                          )}
                        </p>
                      )}
                      {s.manual.map((option, i) => (
                        <button
                          type="button"
                          className="block text-left text-accent hover:underline disabled:opacity-50"
                          key={i}
                          disabled={!realm}
                          onClick={() => {
                            clear();
                            setCustom({ ...option, realm });
                            setManual(false);
                            setSearch("");
                          }}
                        >
                          {t("Use", "选用")} · {caption(option)}
                        </button>
                      ))}
                      <a
                        href={"https://cat.eduroam.org/?idp=" + s.id}
                        className="text-accent hover:underline"
                        target="_blank"
                        rel="noreferrer"
                      >
                        {t("Open CAT ↗", "查看官方配置 ↗")}
                      </a>
                    </div>
                  ))}
                  {!results.length && <p className="py-2">{t("No results", "未找到学校")}</p>}
                </div>
              )}
              <input
                ref={file}
                type="file"
                className="hidden"
                accept=".eap-config,.xml"
                onChange={e => {
                  const first = e.target.files?.[0];
                  e.target.value = "";
                  if (first) void loadFile(first);
                }}
              />
              <Button
                size="SM"
                theme="light"
                LeadingIcon={LuUpload}
                text={t("Import .eap-config", "导入 .eap-config")}
                onClick={() => file.current?.click()}
              />
              <p className="text-xs">
                {t(
                  "Use only your institution’s official CAT file. Download it before joining the hotspot.",
                  "仅使用学校官方 CAT 配置。连接设备热点前请先下载文件。",
                )}
              </p>
            </div>
          </details>
          <InputFieldWithLabel
            size="SM"
            id="eduroam-password"
            ref={password}
            label={m.wifi_networks_password()}
            required
            type="password"
            disabled={!ready}
            autoComplete="new-password"
            maxLength={128}
          />
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={remember}
              onChange={e => setRemember(e.target.checked)}
            />
            <span>
              {t(
                "Remember after restart · unencrypted storage",
                "重启后保留账号密码（未加密存储）",
              )}
            </span>
          </label>
          {remember && (
            <p className="text-amber-700 dark:text-amber-400">
              {t(
                "Someone with the device could read your password.",
                "能接触设备的人可能读出你的密码。",
              )}
            </p>
          )}
          <p className="text-xs leading-5">
            {accessPoint
              ? t(
                  "The hotspot will close. Check the Mini W display for its new IP.",
                  "连接时热点将关闭，请在 Mini W 屏幕上查看新 IP。",
                )
              : t(
                  "Use a trusted network. Switching Wi-Fi will disconnect this page.",
                  "请在可信网络下操作。切换 Wi-Fi 后本页会断开。",
                )}
          </p>
          {error && <FieldError error={error} />}
        </fieldset>
        <div className="mt-5 flex justify-end gap-2">
          <Button
            size="SM"
            theme="light"
            disabled={pending || updating}
            text={m.cancel()}
            onClick={onClose}
          />
          <Button
            size="SM"
            theme="primary"
            type="submit"
            disabled={!ready || updating}
            loading={pending}
            text={m.wifi_networks_connect()}
          />
        </div>
      </form>
    </Modal>
  );
}
