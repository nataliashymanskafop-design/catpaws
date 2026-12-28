/* CatPaws New Year announcement, expires 2027-01-04 Kyiv. */
(function(){
'use strict';
if(window.catpawsHoliday2027Loaded)return;window.catpawsHoliday2027Loaded=true;
var end=Date.parse('2027-01-04T00:00:00+02:00'),key='catpaws-holiday-2027-closed';
function day(){return new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Kyiv',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());}
function start(){
if(Date.now()>=end||document.getElementById('catpaws-holiday-2027'))return;
try{if(localStorage.getItem(key)===day())return;}catch(e){}
var prior=document.activeElement,scroll=document.body.style.overflow;
var overlay=document.createElement('div');overlay.id='catpaws-holiday-2027';
overlay.setAttribute('role','dialog');overlay.setAttribute('aria-modal','true');overlay.setAttribute('aria-label','Новорічні канікули CatPaws');
overlay.style.cssText='position:fixed;inset:0;z-index:2147483000;display:flex;align-items:center;justify-content:center;padding:12px;box-sizing:border-box;background:rgba(36,25,18,.65);backdrop-filter:blur(4px)';
var box=document.createElement('div');box.style.cssText='position:relative;width:min(470px,calc((100dvh - 96px)*.8),calc(100vw - 24px));max-height:calc(100dvh - 24px);overflow:auto;border-radius:22px;background:#fdf7f4;box-shadow:0 16px 80px #0006';
var img=document.createElement('img');img.src='https://nataliashymanskafop-design.github.io/catpaws/assets/catpaws-new-year-2027.jpg';img.width=960;img.height=1200;
img.alt='Новорічні канікули CatPaws: з 31 грудня до 3 січня включно. Відпочиваємо та набираємося сил. Замовлення на сайті приймаємо цілодобово. 4 січня відправимо їх із любов’ю до ваших хвостиків. Затишних свят і щасливого Нового року!';
img.style.cssText='display:block;width:100%;height:auto';
var close=document.createElement('button');close.type='button';close.textContent='×';close.setAttribute('aria-label','Закрити оголошення');close.style.cssText='position:absolute;right:8px;top:8px;width:44px;height:44px;border:0;border-radius:50%;background:#fff0e6;color:#24211e;font:32px/1 Arial;cursor:pointer;box-shadow:0 2px 12px #0002';
var ok=document.createElement('button');ok.type='button';ok.textContent='Зрозуміло 🧡';ok.style.cssText='display:block;width:calc(100% - 24px);margin:10px 12px 12px;padding:12px;border:0;border-radius:12px;background:#f46b07;color:#fff;font:bold 16px/1.3 Arial;cursor:pointer';
var expiry;
function dismiss(remember){if(remember){try{localStorage.setItem(key,day());}catch(e){}}overlay.remove();document.body.style.overflow=scroll;document.removeEventListener('keydown',keys);clearTimeout(expiry);if(prior&&prior.focus)prior.focus();}
function keys(e){if(e.key==='Escape')dismiss(true);if(e.key==='Tab'){if(e.shiftKey&&document.activeElement===close){e.preventDefault();ok.focus();}else if(!e.shiftKey&&document.activeElement===ok){e.preventDefault();close.focus();}}}
close.onclick=ok.onclick=function(){dismiss(true);};overlay.onclick=function(e){if(e.target===overlay)dismiss(true);};
box.appendChild(img);box.appendChild(close);box.appendChild(ok);overlay.appendChild(box);document.body.appendChild(overlay);document.body.style.overflow='hidden';document.addEventListener('keydown',keys);close.focus();
expiry=setTimeout(function(){dismiss(false);},Math.min(end-Date.now(),2147483647));
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',function(){setTimeout(start,900);});else setTimeout(start,900);
})();