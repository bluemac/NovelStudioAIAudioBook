import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({mode})=>{
  // Only read the explicit hostname from the backend environment file; no
  // credentials are exposed through the frontend configuration.
  const rootEnv=loadEnv(mode,'..','NOVELSTUDIO_TAILSCALE_HOST');
  const host=(process.env.NOVELSTUDIO_TAILSCALE_HOST || rootEnv.NOVELSTUDIO_TAILSCALE_HOST || '').trim().toLowerCase().replace(/\.$/,'');
  const tailscaleHost=/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){2,}ts\.net$/.test(host) && host.length<=253 ? host : null;
  return {plugins:[react()],server:{allowedHosts:tailscaleHost?[tailscaleHost]:[],proxy:{'/api':{target:process.env.API_TARGET || 'http://127.0.0.1:8000',ws:true}}}};
});
