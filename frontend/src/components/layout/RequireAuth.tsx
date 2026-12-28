import { Navigate, Outlet, useLocation } from "react-router-dom";
import { homePathFor, useAuth, type UiRole } from "../../contexts/AuthContext";
import { Spinner } from "../ui/Loading";

interface RequireAuthProps {
  roles?: UiRole[];
}

export function RequireAuth({ roles }: RequireAuthProps) {
  const { status, uiRole } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return (
      <div className="min-h-screen bg-surface">
        <Spinner />
      </div>
    );
  }

  if (status === "anonymous" || !uiRole) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (roles && !roles.includes(uiRole)) {
    return <Navigate to={homePathFor(uiRole)} replace />;
  }

  return <Outlet />;
}
