function toggleMenu(){
  const nav = document.getElementById('mainNav');
  if(nav){nav.classList.toggle('open');}
}

function initStars(){
  document.querySelectorAll('.star-picker').forEach((picker)=>{
    const input = document.getElementById('scoreInput');
    const buttons = [...picker.querySelectorAll('button')];
    const setScore = (score)=>{
      if(input){input.value = score;}
      buttons.forEach(btn=>btn.classList.toggle('active', Number(btn.dataset.score) <= Number(score)));
    };
    setScore(picker.dataset.current || 5);
    buttons.forEach(btn=>{
      btn.addEventListener('click',()=>setScore(btn.dataset.score));
      btn.addEventListener('mouseenter',()=>buttons.forEach(b=>b.classList.toggle('active', Number(b.dataset.score) <= Number(btn.dataset.score))));
    });
    picker.addEventListener('mouseleave',()=>setScore(input ? input.value : 5));
  });
}

document.addEventListener('DOMContentLoaded', initStars);
