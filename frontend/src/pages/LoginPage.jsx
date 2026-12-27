import React from "react";
import { loginUrl } from "../api/client";
import { useAuth } from "../hooks/useAuth.jsx";
import { Shield, Lock, Server } from "lucide-react";
import bannerImg from "../assets/prime-banner.jpg";
import profileImg from "../assets/prime-profile.jpg";

export default function LoginPage() {
  const auth = useAuth();
  const params = new URLSearchParams(window.location.search);
  const hash = window.location.hash || "";
  const denied = params.get("denied") === "1" || hash.includes("denied=1") || auth.denied;
  return (
    <div className="login-page">
      <div className="login-bg" />
      <div className="login-card login-card-branded">
        <div className="login-banner">
          <img src={bannerImg} alt="Prime Generation server banner" />
        </div>
        <div className="login-card-body">
          <img
            className="login-avatar"
            src={profileImg}
            alt="Prime Generation server profile"
          />
          <div className="kicker">PRIVATE SERVER MANAGEMENT</div>
        <h1>PRIME CONTROL</h1>
        <p className="subtitle">Advanced Discord Server Management Panel</p>
        <p className="muted">Powered by ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ</p>

        {denied ? (
          <div className="denied">
            <h3>ACCESS DENIED</h3>
            <p>This dashboard is private and restricted to its owner.</p>
          </div>
        ) : (
          <a className="btn primary full" href={loginUrl()}>
            <Shield size={18} /> Continue with Discord
          </a>
        )}

        <div className="login-features">
          <div><Lock size={14}/> Owner-only OAuth2</div>
          <div><Server size={14}/> Real bot control</div>
        </div>
        <p className="tiny muted">Only the authorized owner account can access this dashboard.</p>
        </div>
      </div>
    </div>
  );
}
