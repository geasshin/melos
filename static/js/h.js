// Preact + hooks + htm, vendorisés (aucune étape de build). Un seul point d’import pour toute l’app.
import { h, render, Fragment, createContext, cloneElement } from './vendor/preact.mjs';
import { useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback, useContext, useReducer } from './vendor/hooks.mjs';
import htm from './vendor/htm.mjs';

export const html = htm.bind(h);
export {
  h, render, Fragment, createContext, cloneElement,
  useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback, useContext, useReducer,
};
