import { Suspense } from 'react';
import { lazyRetry as lazy } from './lib/lazyRetry';
import { Navigate, Route, Routes, useParams } from 'react-router-dom';
import Layout, { RequireAuth } from './components/Layout';
import { Loading } from './components/ui';

const Home = lazy(() => import('./pages/Home'));
const Track = lazy(() => import('./pages/Track'));
const LiveBoard = lazy(() => import('./pages/LiveBoard'));
const Auth = {
  Login: lazy(() => import('./pages/Auth').then((m) => ({ default: m.Login }))),
  Register: lazy(() => import('./pages/Auth').then((m) => ({ default: m.Register }))),
  Forgot: lazy(() => import('./pages/Auth').then((m) => ({ default: m.Forgot }))),
  Reset: lazy(() => import('./pages/Auth').then((m) => ({ default: m.Reset }))),
};
const Upload = lazy(() => import('./pages/Upload'));
const Dashboard = lazy(() => import('./pages/Dashboard'));
const Orders = lazy(() => import('./pages/Orders'));
const OrderDetail = lazy(() => import('./pages/OrderDetail'));
const Pay = lazy(() => import('./pages/Pay'));
const PaymentStatus = lazy(() => import('./pages/PaymentStatus'));
const Payments = lazy(() => import('./pages/Payments'));
const Profile = lazy(() => import('./pages/Profile'));
const Referrals = lazy(() => import('./pages/Referrals'));
const Notifications = lazy(() => import('./pages/Notifications'));
const Docs = {
  List: lazy(() => import('./pages/Documents').then((m) => ({ default: m.DocList }))),
  New: lazy(() => import('./pages/Documents').then((m) => ({ default: m.DocNew }))),
  Detail: lazy(() => import('./pages/Documents').then((m) => ({ default: m.DocDetail }))),
  Admin: lazy(() => import('./pages/Documents').then((m) => ({ default: m.DocAdmin }))),
};
const Agent = lazy(() => import('./pages/Agent'));
const ClassOrder = lazy(() => import('./pages/ClassOrder'));
const Wallet = lazy(() => import('./pages/Wallet'));
const Issues = lazy(() => import('./pages/Issues'));
const Share = lazy(() => import('./pages/Share'));
const Queue = lazy(() => import('./pages/Queue'));
const CashUp = lazy(() => import('./pages/CashUp'));
const Earnings = lazy(() => import('./pages/Earnings'));
const AdminOrders = lazy(() => import('./pages/AdminOrders'));
const AdminPayments = lazy(() => import('./pages/AdminPayments'));
const Finance = lazy(() => import('./pages/Finance'));
const AdminSettings = lazy(() => import('./pages/AdminSettings'));
const AdminEmail = lazy(() => import('./pages/AdminEmail'));
const AdminOutbox = lazy(() => import('./pages/AdminOutbox'));
const Cares = lazy(() => import('./pages/Cares'));
const AdminCares = lazy(() => import('./pages/AdminCares'));
const AdminErrors = lazy(() => import('./pages/AdminErrors'));
const Privacy = lazy(() => import('./pages/Privacy'));
const AdminTelegram = lazy(() => import('./pages/AdminTelegram'));

function NotFound() {
  return <div className="wrap page"><h1>Page not found</h1><p className="muted">The page you asked for does not exist or has moved.</p><a className="btn primary" href="/">Go home</a></div>;
}
const Redirect = ({ to }) => <Navigate to={to} replace />;
function OrderAlias() { const { id } = useParams(); return <Navigate to={`/orders/${id}`} replace />; }
function PayAlias() { const { id } = useParams(); return <Navigate to={`/orders/${id}/pay`} replace />; }

const guard = (el, roles) => <RequireAuth roles={roles}>{el}</RequireAuth>;

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        {/* the live board is a full-screen display: no site chrome */}
        <Route path="/live-board" element={guard(<LiveBoard />)} />
        <Route path="/queue" element={guard(<Queue />, ['agent', 'admin'])} />
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="kabale" element={<Home />} />
          <Route path="track" element={<Track />} />
          <Route path="share" element={<Share />} />
          <Route path="cares" element={<Cares />} />
          <Route path="privacy" element={<Privacy />} />
          <Route path="impact" element={<Redirect to="/cares" />} />
          <Route path="admin/telegram" element={guard(<AdminTelegram />, ['admin'])} />
          <Route path="admin/errors" element={guard(<AdminErrors />, ['admin'])} />
          <Route path="admin/cares" element={guard(<AdminCares />, ['admin'])} />
          <Route path="auth/login" element={<Auth.Login />} />
          <Route path="auth/register" element={<Auth.Register />} />
          <Route path="auth/forgot" element={<Auth.Forgot />} />
          <Route path="auth/reset/:uid/:token" element={<Auth.Reset />} />
          <Route path="auth/profile" element={<Redirect to="/profile" />} />
          <Route path="documents/new" element={guard(<Docs.New />)} />

          <Route path="upload" element={guard(<Upload />)} />
          <Route path="dashboard" element={guard(<Dashboard />)} />
          <Route path="orders" element={guard(<Orders />)} />
          <Route path="my-orders" element={<Redirect to="/orders" />} />
          <Route path="orders/:id" element={guard(<OrderDetail />)} />
          <Route path="orders/:id/receipt" element={<OrderAlias />} />
          <Route path="orders/:id/passport-receipt" element={<OrderAlias />} />
          <Route path="orders/:id/pay" element={guard(<Pay />)} />
          <Route path="orders/:id/payment" element={<PayAlias />} />
          <Route path="payments" element={guard(<Payments />)} />
          <Route path="payments/:id" element={guard(<PaymentStatus />)} />
          <Route path="profile" element={guard(<Profile />)} />
          <Route path="referrals" element={guard(<Referrals />)} />
          <Route path="notifications" element={guard(<Notifications />)} />
          <Route path="documents" element={guard(<Docs.List />)} />
          <Route path="documents/my-requests" element={<Redirect to="/documents" />} />
          <Route path="documents/:id" element={guard(<Docs.Detail />)} />

          <Route path="class/:code" element={guard(<ClassOrder />)} />
          <Route path="wallet" element={guard(<Wallet />)} />
          <Route path="issues" element={guard(<Issues />, ['agent', 'admin'])} />
          <Route path="cashup" element={guard(<CashUp />, ['agent', 'admin'])} />
          <Route path="agent" element={guard(<Agent />, ['agent', 'admin'])} />
          <Route path="earnings" element={guard(<Earnings />, ['agent'])} />
          <Route path="admin" element={guard(<AdminOrders />, ['admin'])} />
          <Route path="admin/payments" element={guard(<AdminPayments />, ['admin'])} />
          <Route path="admin/finance" element={guard(<Finance />, ['admin'])} />
          <Route path="admin/documents" element={guard(<Docs.Admin />, ['agent', 'admin'])} />
          <Route path="admin/settings" element={guard(<AdminSettings />, ['admin'])} />
          <Route path="admin/email" element={guard(<AdminEmail />, ['admin'])} />
          <Route path="admin/outbox" element={guard(<AdminOutbox />, ['admin'])} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
