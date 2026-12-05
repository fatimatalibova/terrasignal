import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../api/client";
import type { AOI, Project, SystemStatus, User } from "../types";

interface WorkspaceContextValue {
  user: User | null;
  systemStatus: SystemStatus | null;
  projects: Project[];
  aois: AOI[];
  activeProjectId: string | null;
  activeAoiId: string | null;
  activeAoi: AOI | null;
  loading: boolean;
  setActiveProjectId: (id: string) => void;
  setActiveAoiId: (id: string) => void;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    organization: string;
  }) => Promise<void>;
  logout: () => void;
  refreshWorkspace: () => Promise<void>;
}

const WorkspaceContext = createContext<WorkspaceContextValue | undefined>(undefined);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [aois, setAois] = useState<AOI[]>([]);
  const [activeProjectId, setActiveProjectIdState] = useState<string | null>(null);
  const [activeAoiId, setActiveAoiIdState] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshWorkspace = useCallback(async () => {
    const token = localStorage.getItem("terrasignal_token");
    if (!token) {
      setUser(null);
      setProjects([]);
      setAois([]);
      setLoading(false);
      return;
    }
    try {
      const [me, projList, aoiList] = await Promise.all([
        api.me(),
        api.listProjects(),
        api.listAois(),
      ]);
      setUser(me);
      setProjects(projList);
      setAois(aoiList);

      setActiveProjectIdState((prev) =>
        prev && projList.some((p) => p.id === prev) ? prev : projList[0]?.id ?? null
      );
      setActiveAoiIdState((prev) =>
        prev && aoiList.some((a) => a.id === prev) ? prev : aoiList[0]?.id ?? null
      );
    } catch {
      localStorage.removeItem("terrasignal_token");
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    api
      .getSystemStatus()
      .then(setSystemStatus)
      .catch(() => setSystemStatus(null));
    refreshWorkspace();
  }, [refreshWorkspace]);

  const login = async (email: string, password: string) => {
    const res = await api.login(email, password);
    localStorage.setItem("terrasignal_token", res.access_token);
    setUser(res.user);
    await refreshWorkspace();
  };

  const register = async (payload: {
    email: string;
    full_name: string;
    password: string;
    organization: string;
  }) => {
    const res = await api.register(payload);
    localStorage.setItem("terrasignal_token", res.access_token);
    setUser(res.user);
    await refreshWorkspace();
  };

  const logout = () => {
    localStorage.removeItem("terrasignal_token");
    setUser(null);
    setProjects([]);
    setAois([]);
    setActiveProjectIdState(null);
    setActiveAoiIdState(null);
  };

  const setActiveProjectId = (id: string) => {
    setActiveProjectIdState(id);
    const matching = aois.find((a) => a.project_id === id);
    if (matching) setActiveAoiIdState(matching.id);
  };

  const setActiveAoiId = (id: string) => {
    setActiveAoiIdState(id);
    const target = aois.find((a) => a.id === id);
    if (target) setActiveProjectIdState(target.project_id);
  };

  const activeAoi = aois.find((a) => a.id === activeAoiId) ?? null;

  return (
    <WorkspaceContext.Provider
      value={{
        user,
        systemStatus,
        projects,
        aois,
        activeProjectId,
        activeAoiId,
        activeAoi,
        loading,
        setActiveProjectId,
        setActiveAoiId,
        login,
        register,
        logout,
        refreshWorkspace,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return ctx;
}
