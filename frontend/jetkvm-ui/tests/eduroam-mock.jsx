import React from "react";
import { createRoot } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router";

import "../src/index.css";
import WifiNetworksCard from "../src/components/WifiNetworksCard";
import { useRTCStore } from "../src/hooks/stores";

const channel = new EventTarget();
window.testRequests = [];
channel.readyState = "open";
channel.send = raw => {
  const request = JSON.parse(raw);
  const { method, id } = request;
  if (method === "saveEduroam" || method === "saveWifiNetwork") window.testRequests.push(request);
  const result =
    method === "getWifiSettings"
      ? {
          available: true,
          networks: [],
          access_point: true,
          max_networks: 8,
          band: "auto",
        }
      : method === "getWifiAccessPoint"
        ? {
            available: true,
            enabled: true,
            active: true,
            stations: 1,
            ssid: "JetKVM_A1B2C3",
            password: "••••••••",
            channel: 6,
          }
        : true;
  setTimeout(
    () =>
      channel.dispatchEvent(
        new MessageEvent("message", {
          data: JSON.stringify({ jsonrpc: "2.0", result, id }),
        }),
      ),
    20,
  );
};
useRTCStore.setState({ rpcDataChannel: channel });
const router = createMemoryRouter([{ path: "/", element: <WifiNetworksCard /> }]);
createRoot(document.querySelector("#root")).render(<RouterProvider router={router} />);
