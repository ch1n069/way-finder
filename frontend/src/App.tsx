import { useEffect, useState } from "react";
import { MapContainer, TileLayer } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { API_URL, getHealth } from "./api";

export default function App() {
  const [status, setStatus] = useState("checking…");

  useEffect(() => {
    getHealth()
      .then((data) => setStatus(data.status))
      .catch(() => setStatus("unreachable"));
  }, []);

  return (
    <div className="flex h-screen text-sm text-gray-900">
      <aside className="w-[340px] flex-none overflow-auto border-r border-gray-200 p-4">
        <h1 className="mb-2 text-base font-semibold">Weather-aware truck routing</h1>
        <p>
          Backend ({API_URL}):{" "}
          <strong className={status === "ok" ? "text-green-700" : "text-red-700"}>{status}</strong>
        </p>
      </aside>
      <MapContainer className="flex-1" center={[39.5, -98.35]} zoom={4} preferCanvas>
        <TileLayer
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution="&copy; OpenStreetMap contributors"
        />
      </MapContainer>
    </div>
  );
}
