import{r as e}from"./rolldown-runtime-XKyaHtl9.js";import{a as t,t as n}from"./react-vendor-DT5bB3Qs.js";import{d as r,u as i}from"./index-bqD8kMM9.js";import{a,c as o,i as s,s as c}from"./styles-3uuPo60y.js";var l=e(t(),1),u=n(),d=`<div style="display:flex; flex-direction:column; width:100%; height:100%; text-align:center;">
  <div style="flex:1; min-width:0; min-height:0; overflow:hidden;">
    <div class="auto-text">
      <h1>HELLO WORLD</h1>
    </div>
  </div>
  <div style="flex:1; min-width:0; min-height:0; overflow:hidden;">
    <div class="auto-text">
      <p>Custom HTML</p>
    </div>
  </div>
</div>`;function f({onClose:e,onSelect:t}){let[n,f]=(0,l.useState)(d);return(0,u.jsx)(i,{title:`Add custom HTML`,width:`max-w-2xl`,onClose:e,onSubmit:()=>t(n),footer:(0,u.jsxs)(u.Fragment,{children:[(0,u.jsx)(`button`,{type:`button`,onClick:e,className:o,children:`Cancel`}),(0,u.jsx)(`button`,{type:`submit`,className:c,children:`Add to label`})]}),children:(0,u.jsxs)(`div`,{children:[(0,u.jsx)(r,{label:`HTML with inline styles`,children:(0,u.jsx)(`textarea`,{value:n,onChange:e=>f(e.target.value),rows:12,spellCheck:!1,className:`${a} font-mono`})}),(0,u.jsxs)(`p`,{className:s,children:[`Put text in an element with the class `,(0,u.jsx)(`code`,{children:`auto-text`}),` and leave out font sizes. Its size then follows the box around it.`]})]})})}export{f as default};