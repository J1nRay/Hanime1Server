const dialog=document.querySelector('dialog')
const art=document.querySelector('#art')
const canvas=document.querySelector('canvas')
const save=document.querySelector('#save')
const ctx=canvas.getContext('2d')
function label(text,x,y,size,color){
  ctx.fillStyle=color
  ctx.font='bold '+size+'px "Microsoft YaHei", sans-serif'
  ctx.fillText(text,x,y)
}
function showCard(file){
  save.href=canvas.toDataURL('image/png')
  save.download=file+'.png'
  dialog.showModal()
}
const chairs=[...document.querySelectorAll('[data-seat]')]
const rooms=[...document.querySelectorAll('.rooms a')]
const tour=document.querySelector('#tour')
const enter=document.querySelector('#enter')
let seat
async function ticket(code){
  seat=code
  chairs.forEach(chair=>chair.setAttribute('aria-pressed',chair.dataset.seat===code))
  document.querySelector('.box p').textContent='已选 '+code+'，点击座位可以再次取票或换座。'
  document.querySelector('#prize').textContent='海岸线末班车 · '+code
  await art.decode()
  if(location.hash!=='#seat-'+code)return
  canvas.width=1200
  canvas.height=540
  ctx.fillStyle='#ffe6bc'
  ctx.fillRect(0,0,1200,540)
  ctx.drawImage(art,840,3,825,459,24,24,664,370)
  label('海岸线末班车',35,486,65,'#35162a')
  label('PIXEL CINEMA',742,98,46,'#a02c3e')
  label('像素电影院　/　纪念票',744,154,30,'#35162a')
  label('一号厅　　20:30',744,229,40,'#35162a')
  label(code,735,387,144,'#a02c3e')
  ctx.fillStyle='#35162a'
  for(let i=0;i<49;i++)ctx.fillRect(744+i*8,435,[4,2,7,5,2][i%5],57)
  for(let y=0;y<540;y+=19)ctx.fillRect(712,y,3,10)
  showCard('像素电影院-'+code)
}
function showRoom(index){
  rooms.forEach((a,i)=>{
    if(i===index)a.setAttribute('aria-current','location')
    else a.removeAttribute('aria-current')
    document.querySelector(a.hash).hidden=i!==index
  })
}
function route(){
  const choice=chairs.find(c=>'#seat-'+c.dataset.seat===location.hash)
  if(choice){ticket(choice.dataset.seat);return}
  if(dialog.open)dialog.close()
  const index=rooms.findIndex(a=>a.hash===location.hash)
  if(index>=0){
    showRoom(index)
    tour.scrollIntoView()
  }
}
chairs.forEach(chair=>chair.onclick=()=>{location.hash='seat-'+chair.dataset.seat})
dialog.onclose=()=>{
  if(location.hash==='#seat-'+seat)history.replaceState(null,'','#seats')
}
enter.onclick=()=>dialog.close()
showRoom(0)
addEventListener('hashchange',route)
route()
