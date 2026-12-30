import '@fontsource/hanken-grotesk/latin-400.css';
import '@fontsource/hanken-grotesk/latin-600.css';
import '@fontsource/hanken-grotesk/latin-700.css';
import '@fontsource/hanken-grotesk/latin-800.css';
import './styles.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Route, Routes } from 'react-router';
import { Home, Login, Register, Verify } from './pages/start';
import { Apply, ApplicationPage, HelpPage, LoanPage, My } from './pages/customer';
import { Admin, Queue, Review } from './pages/staff';
import { TestTools } from './pages/testtools';
import { AppProvider, Guard, Layout, Title } from './ui';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <AppProvider>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Home />} />
            <Route path="login" element={<Login />} />
            <Route path="register" element={<Register />} />
            <Route path="verify" element={<Verify />} />
            <Route path="test-tools" element={<TestTools />} />
            <Route element={<Guard roles={['CUSTOMER']} />}>
              <Route path="my" element={<My />} />
              <Route path="apply" element={<Apply />} />
              <Route path="applications/:id" element={<ApplicationPage />} />
              <Route path="loans/:id" element={<LoanPage />} />
              <Route path="help" element={<HelpPage />} />
            </Route>
            <Route element={<Guard roles={['OFFICER', 'MANAGER']} />}>
              <Route path="staff" element={<Queue />} />
              <Route path="staff/:id" element={<Review />} />
            </Route>
            <Route element={<Guard roles={['ADMIN']} />}><Route path="admin" element={<Admin />} /></Route>
            <Route path="*" element={<main className="wrap narrow"><Title>Page not found</Title><p>Check the address, or start again.</p><Link to="/">Go to the start page</Link></main>} />
          </Route>
        </Routes>
      </AppProvider>
    </BrowserRouter>
  </StrictMode>,
);
